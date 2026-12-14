"""Windows Native Wi-Fi (wlanapi.dll) and router prober ingestion."""

from __future__ import annotations

import ctypes
from ctypes import c_char, c_long, c_ubyte, c_uint, c_ulong, c_ushort, c_void_p
from ctypes.wintypes import BOOL, DWORD, HANDLE, ULONG, WCHAR
import socket
import struct
import time

from xray_vision.ingest.base import SignalSource, SignalSourceError
from xray_vision.models import SignalSample

DOT11_SSID_MAX_LENGTH = 32
WLAN_MAX_NAME_LENGTH = 256
WLAN_INTERFACE_STATE_CONNECTED = 1
WLAN_INTF_OPCODE_CURRENT_CONNECTION = 7
WLAN_INTF_OPCODE_CHANNEL_NUMBER = 8
WLAN_INTF_OPCODE_RSSI = 0x10000102
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value


class GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", c_ulong),
        ("Data2", c_ushort),
        ("Data3", c_ushort),
        ("Data4", c_ubyte * 8),
    ]


class DOT11_SSID(ctypes.Structure):
    _fields_ = [
        ("uSSIDLength", ULONG),
        ("ucSSID", c_char * DOT11_SSID_MAX_LENGTH),
    ]


class WLAN_INTERFACE_INFO(ctypes.Structure):
    _fields_ = [
        ("InterfaceGuid", GUID),
        ("strInterfaceDescription", WCHAR * WLAN_MAX_NAME_LENGTH),
        ("isState", c_uint),
    ]


class WLAN_INTERFACE_INFO_LIST(ctypes.Structure):
    _fields_ = [
        ("dwNumberOfItems", DWORD),
        ("dwIndex", DWORD),
        ("InterfaceInfo", WLAN_INTERFACE_INFO * 1),
    ]


class WLAN_ASSOCIATION_ATTRIBUTES(ctypes.Structure):
    _fields_ = [
        ("dot11Ssid", DOT11_SSID),
        ("dot11BssType", c_uint),
        ("dot11Bssid", c_ubyte * 6),
        ("dot11PhyType", c_uint),
        ("uPhyIndex", ULONG),
        ("wlanSignalQuality", ULONG),
        ("ulRxRate", ULONG),
        ("ulTxRate", ULONG),
    ]


class WLAN_SECURITY_ATTRIBUTES(ctypes.Structure):
    _fields_ = [
        ("bSecurityEnabled", BOOL),
        ("bOneXEnabled", BOOL),
        ("dot11AuthAlgorithm", c_uint),
        ("dot11CipherAlgorithm", c_uint),
    ]


class WLAN_CONNECTION_ATTRIBUTES(ctypes.Structure):
    _fields_ = [
        ("isState", c_uint),
        ("wlanConnectionMode", c_uint),
        ("strProfileName", WCHAR * WLAN_MAX_NAME_LENGTH),
        ("wlanAssociationAttributes", WLAN_ASSOCIATION_ATTRIBUTES),
        ("wlanSecurityAttributes", WLAN_SECURITY_ATTRIBUTES),
    ]


class IP_OPTION_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("Ttl", c_ubyte),
        ("Tos", c_ubyte),
        ("Flags", c_ubyte),
        ("OptionsSize", c_ubyte),
        ("OptionsData", c_void_p),
    ]


class ICMP_ECHO_REPLY(ctypes.Structure):
    _fields_ = [
        ("Address", ctypes.c_uint32),
        ("Status", ctypes.c_uint32),
        ("RoundTripTime", ctypes.c_uint32),
        ("DataSize", ctypes.c_uint16),
        ("Reserved", ctypes.c_uint16),
        ("Data", c_void_p),
        ("Options", IP_OPTION_INFORMATION),
    ]


class RouterProber:
    """Sends lightweight active probes to keep the Wi-Fi link busy and measure RTT."""

    def __init__(self, target_ip: str, timeout_ms: int = 200) -> None:
        self._target_ip = target_ip
        self._timeout_ms = timeout_ms
        self._iphlpapi: ctypes.WinDLL | None = None
        self._icmp_handle: int | None = None
        self._target_addr = struct.unpack("<I", socket.inet_aton(target_ip))[0]
        self._udp_sock: socket.socket | None = None

    def open(self) -> None:
        try:
            iphlp = ctypes.windll.iphlpapi
            iphlp.IcmpCreateFile.restype = ctypes.c_void_p
            iphlp.IcmpCloseHandle.argtypes = [ctypes.c_void_p]
            iphlp.IcmpSendEcho.argtypes = [
                ctypes.c_void_p,
                ctypes.c_uint32,
                c_void_p,
                ctypes.c_uint16,
                c_void_p,
                c_void_p,
                ctypes.c_uint32,
                ctypes.c_uint32,
            ]
            iphlp.IcmpSendEcho.restype = ctypes.c_uint32
            handle = iphlp.IcmpCreateFile()
            if handle and handle != INVALID_HANDLE_VALUE:
                self._iphlpapi = iphlp
                self._icmp_handle = handle
                return
        except OSError:
            pass

        # Fallback: non-blocking UDP stimulus keeps driver RSSI fresh without ICMP privileges.
        self._udp_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._udp_sock.setblocking(False)

    def probe(self) -> float | None:
        if self._iphlpapi is not None and self._icmp_handle is not None:
            payload = ctypes.create_string_buffer(b"xray-vision-probe", 17)
            reply_buf = ctypes.create_string_buffer(ctypes.sizeof(ICMP_ECHO_REPLY) + 64)
            t0 = time.perf_counter()
            count = self._iphlpapi.IcmpSendEcho(
                self._icmp_handle,
                self._target_addr,
                payload,
                17,
                None,
                reply_buf,
                len(reply_buf),
                self._timeout_ms,
            )
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            if count > 0:
                reply = ICMP_ECHO_REPLY.from_buffer_copy(reply_buf)
                if reply.Status == 0:
                    return round(max(elapsed_ms, float(reply.RoundTripTime)), 3)
            return None

        if self._udp_sock is not None:
            try:
                self._udp_sock.sendto(b"xv", (self._target_ip, 33434))
            except OSError:
                pass
        return None

    def close(self) -> None:
        if self._iphlpapi is not None and self._icmp_handle is not None:
            try:
                self._iphlpapi.IcmpCloseHandle(self._icmp_handle)
            except OSError:
                pass
            self._icmp_handle = None
        if self._udp_sock is not None:
            self._udp_sock.close()
            self._udp_sock = None


def _format_bssid(raw: c_ubyte * 6) -> str:
    return ":".join(f"{b:02x}" for b in raw)


def _decode_ssid(ssid_struct: DOT11_SSID) -> str:
    length = min(int(ssid_struct.uSSIDLength), DOT11_SSID_MAX_LENGTH)
    return bytes(ssid_struct.ucSSID[:length]).decode("utf-8", errors="replace")


class WindowsWlanSource(SignalSource):
    """Samples RSSI (dBm), link quality, and rates from Windows wlanapi.dll."""

    name = "windows_wlan"

    def __init__(
        self,
        router_ip: str = "192.168.0.1",
        probe_enabled: bool = True,
        probe_timeout_ms: int = 200,
        interface_query: str | None = None,
    ) -> None:
        self._router_ip = router_ip
        self._probe_enabled = probe_enabled
        self._probe_timeout_ms = probe_timeout_ms
        self._interface_query = interface_query.lower() if interface_query else None
        self._wlanapi: ctypes.WinDLL | None = None
        self._client_handle = HANDLE()
        self._interface_guid: GUID | None = None
        self._interface_desc: str = ""
        self._prober: RouterProber | None = None

    def open(self) -> None:
        try:
            wlan = ctypes.windll.wlanapi
        except OSError as exc:
            raise SignalSourceError(
                "wlanapi.dll could not be loaded. Windows Native Wi-Fi is required for live mode."
            ) from exc

        negotiated = DWORD(0)
        res = wlan.WlanOpenHandle(DWORD(2), None, ctypes.byref(negotiated), ctypes.byref(self._client_handle))
        if res != 0:
            hint = ""
            if res == 5:
                hint = (
                    " (Access denied: ensure Windows Location Services / Wi-Fi access is enabled "
                    "and run outside a restricted sandbox.)"
                )
            elif res == 1062:
                hint = " (WLAN AutoConfig service 'wlansvc' is not running.)"
            raise SignalSourceError(f"WlanOpenHandle failed with Windows error {res}{hint}")

        self._wlanapi = wlan
        try:
            self._select_interface()
        except Exception:
            self.close()
            raise

        if self._probe_enabled:
            self._prober = RouterProber(self._router_ip, timeout_ms=self._probe_timeout_ms)
            self._prober.open()

    def _select_interface(self) -> None:
        assert self._wlanapi is not None
        if_list_ptr = ctypes.POINTER(WLAN_INTERFACE_INFO_LIST)()
        res = self._wlanapi.WlanEnumInterfaces(self._client_handle, None, ctypes.byref(if_list_ptr))
        if res != 0:
            raise SignalSourceError(f"WlanEnumInterfaces failed with Windows error {res}")

        try:
            if_list = if_list_ptr.contents
            if if_list.dwNumberOfItems == 0:
                raise SignalSourceError("No Wi-Fi interfaces found on this machine.")

            base_addr = ctypes.addressof(if_list.InterfaceInfo)
            items = (WLAN_INTERFACE_INFO * if_list.dwNumberOfItems).from_address(base_addr)

            chosen: WLAN_INTERFACE_INFO | None = None
            for item in items:
                desc = item.strInterfaceDescription
                if self._interface_query and self._interface_query not in desc.lower():
                    continue
                if item.isState == WLAN_INTERFACE_STATE_CONNECTED:
                    chosen = item
                    break
                if chosen is None:
                    chosen = item

            if chosen is None:
                raise SignalSourceError(
                    f"No Wi-Fi interface matched query '{self._interface_query}'."
                )
            if chosen.isState != WLAN_INTERFACE_STATE_CONNECTED:
                raise SignalSourceError(
                    f"Wi-Fi interface '{chosen.strInterfaceDescription}' is not connected."
                )

            self._interface_guid = GUID.from_buffer_copy(chosen.InterfaceGuid)
            self._interface_desc = chosen.strInterfaceDescription
        finally:
            self._wlanapi.WlanFreeMemory(if_list_ptr)

    def _query_raw(self, opcode: int) -> tuple[ctypes.c_void_p, int]:
        assert self._wlanapi is not None and self._interface_guid is not None
        data_size = DWORD(0)
        data_ptr = ctypes.c_void_p()
        res = self._wlanapi.WlanQueryInterface(
            self._client_handle,
            ctypes.byref(self._interface_guid),
            DWORD(opcode),
            None,
            ctypes.byref(data_size),
            ctypes.byref(data_ptr),
            None,
        )
        if res != 0:
            raise SignalSourceError(f"WlanQueryInterface(opcode={opcode}) failed with error {res}")
        return data_ptr, int(data_size.value)

    def read_sample(self) -> SignalSample:
        if self._wlanapi is None or self._interface_guid is None:
            raise SignalSourceError("WindowsWlanSource is not open.")

        rtt_ms = self._prober.probe() if self._prober is not None else None
        now = time.time()

        conn_ptr, _ = self._query_raw(WLAN_INTF_OPCODE_CURRENT_CONNECTION)
        try:
            conn = WLAN_CONNECTION_ATTRIBUTES.from_address(conn_ptr.value)
            assoc = conn.wlanAssociationAttributes
            quality = int(assoc.wlanSignalQuality)
            rx_rate = int(assoc.ulRxRate)
            tx_rate = int(assoc.ulTxRate)
            ssid = _decode_ssid(assoc.dot11Ssid)
            bssid = _format_bssid(assoc.dot11Bssid)
        finally:
            self._wlanapi.WlanFreeMemory(conn_ptr)

        # Prefer direct driver dBm RSSI; fall back to Windows quality-to-dBm approximation.
        rssi_dbm: float
        try:
            rssi_ptr, _ = self._query_raw(WLAN_INTF_OPCODE_RSSI)
            try:
                rssi_dbm = float(c_long.from_address(rssi_ptr.value).value)
            finally:
                self._wlanapi.WlanFreeMemory(rssi_ptr)
        except SignalSourceError:
            rssi_dbm = (quality / 2.0) - 100.0

        channel: int | None = None
        try:
            chan_ptr, _ = self._query_raw(WLAN_INTF_OPCODE_CHANNEL_NUMBER)
            try:
                channel = int(ULONG.from_address(chan_ptr.value).value)
            finally:
                self._wlanapi.WlanFreeMemory(chan_ptr)
        except SignalSourceError:
            pass

        return SignalSample(
            timestamp=now,
            rssi_dbm=rssi_dbm,
            signal_quality=quality,
            rtt_ms=rtt_ms,
            rx_rate_kbps=rx_rate,
            tx_rate_kbps=tx_rate,
            ssid=ssid,
            bssid=bssid,
            channel_mhz=channel,
            source=f"windows_wlan ({self._interface_desc})",
        )

    def close(self) -> None:
        if self._prober is not None:
            self._prober.close()
            self._prober = None
        if self._wlanapi is not None and self._client_handle:
            try:
                self._wlanapi.WlanCloseHandle(self._client_handle, None)
            except OSError:
                pass
        self._client_handle = HANDLE()
        self._wlanapi = None
        self._interface_guid = None
