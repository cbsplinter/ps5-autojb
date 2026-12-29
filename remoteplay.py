# SPDX-License-Identifier: GPL-3.0-or-later
"""Remote Play without a window: connect, press buttons, get the picture."""
import asyncio
import socket
import sys
import time
import types

# pyremoteplay imports two packages that are only needed for features not used here.
for _name in ("netifaces", "pyps4_2ndscreen", "pyps4_2ndscreen.media_art"):
    sys.modules.setdefault(_name, types.ModuleType(_name))
sys.modules["pyps4_2ndscreen.media_art"].async_search_ps_store = None
sys.modules["pyps4_2ndscreen.media_art"].ResultItem = None

import av  # noqa: E402
import requests  # noqa: E402
from pyremoteplay.controller import Controller  # noqa: E402
from pyremoteplay.protobuf import ProtoHandler  # noqa: E402
from pyremoteplay.receiver import QueueReceiver  # noqa: E402
from pyremoteplay.session import Session  # noqa: E402


class VideoOnly(QueueReceiver):
    last = 0.0  # when the newest picture arrived

    def handle_video(self, frame):
        self._v_queue.append(frame)
        self.last = time.time()

    def _get_video_codec(self):
        self._video_decoder = av.CodecContext.create("h264", "r")

    def decode_video_frame(self, buf):
        frame = None
        try:
            for frame in self._video_decoder.decode(av.Packet(buf)):
                pass
        except av.error.InvalidDataError:
            return None
        return frame

    def close(self):  # PyAV frees the decoder itself
        self._video_decoder = None
        self._v_queue.clear()

    def handle_audio_data(self, buf):
        pass


class OneHost(Session):
    """A session with a console that discover() already found."""

    def __init__(self, info, *args, **kwargs):
        self._info = info
        super().__init__(*args, **kwargs)
        self._type = info["host-type"]

    async def _check_host(self):
        return True, self._info["status-code"] == 200, self._info

    def _send_auth_request(self, request_type, headers, stream):
        # The library gives up after 3 seconds, which is too soon after a disconnect.
        return requests.get(self._get_rp_url(request_type), headers=headers, stream=stream, timeout=12)


def discover(host, timeout=1.0):
    """Ask the console what it is doing. Returns {} when it does not answer."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.settimeout(timeout)
        try:
            sock.sendto(b"SRCH * HTTP/1.1\ndevice-discovery-protocol-version:00030010\n", (host, 9302))
            text = sock.recv(2048).decode("utf-8", "replace")
        except OSError:
            return {}
    if not text.startswith("HTTP/1.1 "):
        return {}
    lines = text.splitlines()
    info = dict(line.split(":", 1) for line in lines[1:] if ":" in line)
    info["status"] = lines[0].split()[1]
    return info


def chiaki_pairing(mac):
    """Read this PC's pairing from chiaki-ng's own settings (Windows)."""
    import winreg

    def raw(key, name):
        value, _ = winreg.QueryValueEx(key, name)
        if isinstance(value, bytes):
            value = value.decode("utf-16-le")
        if value.startswith("@ByteArray(") and ")" in value:
            value = value[len("@ByteArray("):value.rindex(")")]
        return value.encode("latin-1")

    base = r"Software\Chiaki\Chiaki\registered_hosts"
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, base) as hosts:
        for index in range(winreg.QueryInfoKey(hosts)[0]):
            with winreg.OpenKey(hosts, winreg.EnumKey(hosts, index)) as key:
                if raw(key, "server_mac").hex().upper() == mac.upper():
                    return raw(key, "rp_regist_key").rstrip(b"\0"), raw(key, "rp_key")
    raise RuntimeError("This PC is not paired with that PS5 in chiaki-ng")


class RemotePlay:
    def __init__(self, host, info, regist_key, rp_key):
        mac = info["host-id"]
        profile = {"hosts": {mac: {"data": {"RegistKey": regist_key.hex(), "RP-Key": rp_key.hex()}}}}
        info = dict(info, **{"status-code": int(info["status"])})
        self.video = VideoOnly(max_frames=2)
        self.session = OneHost(info, host, profile, receiver=self.video, resolution="720p", fps="low")
        self.pad = Controller()
        self.pad.connect(self.session)

    async def __aenter__(self):
        try:
            if not await asyncio.wait_for(self.session.start(), 30):
                raise ConnectionError(self.session.error or "Remote Play did not start")
            if not await self.session.async_wait(10):
                raise ConnectionError(self.session.error or "Remote Play was not ready in time")
        except BaseException:
            await self.__aexit__()
            raise
        self.pad.start()
        return self

    async def __aexit__(self, *_):
        self.pad.stop()
        # The library's own goodbye does not reach the console, which then stays
        # "in use" for about ten seconds.
        if self.session.is_ready:
            self.session.stream.send_data(ProtoHandler.disconnect_payload(), 1, 1)
            await asyncio.sleep(0.5)
        self.session.stop()
        await asyncio.sleep(0.5)

    async def picture(self, timeout=10):
        """The newest picture as an RGB array. Never one from a frozen stream."""
        end = time.time() + timeout
        while time.time() < end:
            if self.session.is_stopped:
                raise ConnectionError(self.session.error or "Remote Play stopped")
            frame = self.video.get_latest_video_frame()
            if frame is not None and time.time() - self.video.last < 0.5:
                return frame.to_ndarray(format="rgb24")
            await asyncio.sleep(0.1)
        raise ConnectionError("No picture from the PS5")

    async def press(self, button, wait=1.0):
        await self.pad.async_button(button, "tap", 0.12)
        await asyncio.sleep(wait)
