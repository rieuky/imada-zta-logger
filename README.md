# imada-zta-logger

Log an **IMADA ZTA** digital force gauge over USB on Linux at the sampling rate you choose, to CSV.
Python 3 + pyserial, one file.

[日本語](README.ja.md)

> **Unofficial.** Not affiliated with or endorsed by IMADA Co., Ltd. "IMADA" and "ZTA" are names of
> their products. MIT licensed, no warranty: use at your own risk.

```bash
git clone https://github.com/rieuky/imada-zta-logger.git && cd imada-zta-logger
sudo apt install python3-serial        # or: pip install pyserial
python3 imada_log.py --hz 100          # 100 Hz until Ctrl-C
```

## How it works

- The gauge is a USB virtual serial port (CDC-ACM), 19200 bps 8N1. Commands are uppercase ASCII + CR,
  from the "Command Table (RS232C & USB communication)" in the ZTA manual:

  | command | meaning |
  |---|---|
  | `XAG` | start continuous output, 2000 /s |
  | `XAg` | start continuous output, 10 /s |
  | `XAS` | stop continuous output |
  | `XAR` | one reading |

- **Continuous output is off after a power cycle.** The script sends `XAS` + `XAG` at start and `XAS` at exit.
- Frames look like `f+00.00+000000000O30` and end with CR; the script reads the leading value (display unit;
  on the ZTA tension is negative, compression positive).
- It receives 2000 frames/s and reduces them on the PC to `--hz`: `--mode mean` (default, average of each bin)
  or `--mode sample` (last frame of each bin).
- Frame times are counted at 2000/s from the first frame and the anchor follows the PC clock slowly, so USB
  delivery jitter does not enter the timestamps. Keep the PC NTP-synced to compare with other devices.

## Setup (once)

Plug in the gauge (powered on) and check:

```bash
ls -l /dev/serial/by-id/ | grep -i imada     # usb-IMADA_IMADA_ZT_Series_...-if00 -> ../../ttyACMx
```

If there is no port:

- **cdc_acm does not bind** (seen on Ubuntu with kernel 7.0; Raspberry Pi OS bound it by itself). If `lsusb`
  shows `1412:0100 IMADA` but no ttyACM appears, register the ID (until reboot):
  ```bash
  echo 1412 0100 | sudo tee /sys/bus/usb/drivers/cdc_acm/new_id
  ```
- **Permission denied**: the port is `root:dialout`. `sudo usermod -aG dialout $USER`, then log in again.

Or install the udev rule (binds cdc_acm, makes the port rw for all, adds `/dev/imada`; not yet tested on hardware),
then re-plug the gauge:

```bash
sudo cp 99-imada-zta.rules /etc/udev/rules.d/ && sudo udevadm control --reload
```

## Usage

```bash
python3 imada_log.py --hz 100                                   # until Ctrl-C
python3 imada_log.py --hz 500 --duration 60 --label pull_test
python3 imada_log.py --hz 2000 --mode sample --out ~/gauge_logs # every frame
```

| option | default | |
|---|---|---|
| `--hz` | 100 | output rate, ≤ 2000. Divisors of 2000 give equal bins (1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 400, 500, 1000, 2000) |
| `--mode` | mean | `mean` or `sample` |
| `--duration` | 0 | seconds, 0 = until Ctrl-C |
| `--port` | auto | `/dev/serial/by-id/*IMADA*`, or e.g. `/dev/ttyACM1` |
| `--out`, `--label` | `.`, `gauge` | writes `<out>/<date_time>_<label>_<hz>hz.csv` |

A status line every second shows the frame rate (~2000/s) and mean/min/max.

CSV columns: `t` UNIX time of the bin centre [s] (PC clock), `elapsed` [s] since the first frame,
`force` (display unit, tension negative), `n` frames in the bin (20 at 100 Hz).

## Troubleshooting

| message | fix |
|---|---|
| `no IMADA gauge under /dev/serial/by-id/` | cable / power; if `lsusb` shows IMADA, register the ID with cdc_acm (above) |
| `Permission denied` | `dialout` group or the udev rule |
| `no data from the gauge` | put the gauge on the measuring screen; power-cycle it |

Stay below the gauge's rated capacity (OVER LOAD on the display).

## Tested

- ZTA-50N on Raspberry Pi OS: continuous output with `XAG` (2000.4 frames/s, 0 bad frames), with the logger
  this script was derived from.
- `imada_log.py` itself against a simulated gauge (pseudo-terminal) at 100 Hz mean, 2000 Hz sample and 30 Hz:
  values, frames per bin, timestamps and `XAS` on exit. Not yet run on the real gauge.
- The udev rule is untested.

## License

[MIT](LICENSE)
