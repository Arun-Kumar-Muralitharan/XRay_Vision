# XRay_Vision (Stage 1)

Pure-Python Wi-Fi motion sensing monitor designed for a **TP-Link Archer C5** router and a **Windows laptop**, with a modular pipeline ready for Stage 2 CSI adapters (`esp-csi` or Linux PicoScenes).

## Quick Start

Zero external dependencies are required (Python 3.11+ standard library only).

```powershell
python run.py
```

By default this:
1. Opens Windows Native Wi-Fi (`wlanapi.dll`) and sends lightweight ICMP/UDP probes to `192.168.0.1` at `20 Hz`.
2. Runs an online **Hampel outlier filter** + **0.3–5.0 Hz Butterworth bandpass** + **adaptive baseline Z-score detector**.
3. Launches the live browser dashboard at `http://127.0.0.1:8765`.

*(If Windows WLAN access is blocked or disconnected, `--mode auto` falls back to the built-in synthetic signal simulator so you can still test the UI and DSP pipeline.)*

### Useful Flags

```powershell
# Specify your Archer C5 IP if different from 192.168.0.1
python run.py --router-ip 192.168.1.1

# Require live Windows WLAN (fail fast instead of falling back to simulator)
python run.py --mode live

# Force synthetic simulator mode
python run.py --mode demo
```

## Running Tests

```powershell
python -m unittest discover -s tests -v
```
