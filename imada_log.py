#!/usr/bin/env python3
"""Log an IMADA ZTA force gauge (USB virtual COM) on Linux at a chosen rate.

    python3 imada_log.py --hz 100                     # 100 Hz, until Ctrl-C
    python3 imada_log.py --hz 500 --duration 60 --label pull_test
    python3 imada_log.py --hz 2000 --mode sample      # every frame, no averaging

The gauge is put into continuous output at 2000 frames/s (command XAG) and the frames are
reduced to --hz on the PC:
  --mode mean    average of the frames in each 1/hz bin (default; less noise)
  --mode sample  the last frame in each bin (plain decimation)
--hz must divide 2000 for evenly spaced bins (1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 400, 500,
1000, 2000); other values work but the bins then hold unequal numbers of frames.

CSV columns:
  t        UNIX time [s] of the bin centre (PC clock; keep the PC NTP-synced to compare devices)
  elapsed  [s] since the first frame
  force    gauge value in the gauge's display unit (ZTA: compression +, tension -)
  n        frames averaged in the bin

Commands (ZTA manual, "Command Table (RS232C & USB communication)"; uppercase ASCII + CR,
19200 bps 8N1): XAG continuous 2000/s, XAg continuous 10/s, XAS stop continuous, XAR one reading.
The continuous mode is off after a power cycle; this script sends XAS + XAG at start and XAS at exit.

Needs: python3, pyserial (pip install pyserial / apt install python3-serial).
"""
import argparse
import glob
import os
import signal
import sys
import time

import serial

FRAME_RATE = 2000.0        # XAG


def find_port():
    c = sorted(glob.glob('/dev/serial/by-id/*IMADA*'))
    if c:
        return c[0]
    sys.exit('no IMADA gauge under /dev/serial/by-id/  (USB cable / gauge on? cdc_acm bound? see README)')


def parse(fr):
    """b'f+00.00+000000000O30' -> 0.0 ; also tolerates a value without the leading letter."""
    s = fr.strip()
    i = 0
    while i < len(s) and s[i:i + 1] not in (b'+', b'-'):
        i += 1
    j = i + 1
    while j < len(s) and s[j:j + 1] not in (b'+', b'-') and not s[j:j + 1].isalpha():
        j += 1
    return float(s[i:j])


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--hz', type=float, default=100.0, help='output rate [Hz] (<= 2000)')
    ap.add_argument('--mode', choices=['mean', 'sample'], default='mean')
    ap.add_argument('--duration', type=float, default=0.0, help='[s], 0 = until Ctrl-C')
    ap.add_argument('--port', help='serial device (default: /dev/serial/by-id/*IMADA*)')
    ap.add_argument('--out', default='.', help='output directory')
    ap.add_argument('--label', default='gauge')
    ap.add_argument('--quiet', action='store_true', help='no 1 s status lines')
    a = ap.parse_args()
    if not 0 < a.hz <= FRAME_RATE:
        sys.exit('--hz must be in (0, 2000]')
    if abs(FRAME_RATE / a.hz - round(FRAME_RATE / a.hz)) > 1e-9:
        print('note: %g Hz does not divide 2000, bins hold unequal frame counts' % a.hz, file=sys.stderr)

    port_name = a.port or find_port()
    try:
        port = serial.Serial(port_name, 19200, timeout=0.05)
    except serial.SerialException as e:
        sys.exit('%s\n(permission denied? add yourself to the dialout group, see README)' % e)
    port.write(b'XAS\r')
    time.sleep(0.2)
    port.reset_input_buffer()
    port.write(b'XAG\r')

    os.makedirs(a.out, exist_ok=True)
    path = os.path.join(a.out, '%s_%s_%ghz.csv' % (time.strftime('%Y%m%d_%H%M%S'), a.label, a.hz))
    stop = [False]
    signal.signal(signal.SIGINT, lambda *_: stop.__setitem__(0, True))
    signal.signal(signal.SIGTERM, lambda *_: stop.__setitem__(0, True))

    dt = 1.0 / FRAME_RATE
    T = 1.0 / a.hz
    t0 = None              # PC time of frame 0
    k = 0                  # frames received
    bin_i, acc, nacc, last = 0, 0.0, 0, None
    rows = bad = 0
    tail = b''
    t_start = t_stat = time.time()
    win = []
    print('gauge %s -> %s  (%g Hz, %s)' % (port_name, path, a.hz, a.mode), flush=True)
    try:
        with open(path, 'w', buffering=1 << 16) as f:
            f.write('t,elapsed,force,n\n')

            def flush_bin():
                nonlocal rows
                v = acc / nacc if a.mode == 'mean' else last
                tc = (bin_i + 0.5) * T
                f.write('%.6f,%.6f,%.4f,%d\n' % (t0 + tc, tc, v, nacc))
                rows += 1

            while not stop[0] and (a.duration <= 0 or time.time() - t_start < a.duration):
                chunk = port.read(4096)
                now = time.time()
                if not chunk:
                    if now - t_start > 3 and k == 0:
                        sys.exit('no data from the gauge (display on the measuring screen?)')
                    continue
                frames = (tail + chunk).split(b'\r')
                tail = frames.pop()
                if not frames:
                    continue
                # frame times: counted at 2000/s from the first frame; the anchor t0 follows the PC
                # clock slowly (USB only adds delay, so early arrivals pull t0 back faster)
                if t0 is None:
                    t0 = now - (len(frames) - 1) * dt
                else:
                    err = now - (t0 + (k + len(frames) - 1) * dt)
                    t0 += 0.5 * err if err < 0 else 0.002 * err
                for fr in frames:
                    if not fr.strip():
                        continue
                    try:
                        v = parse(fr)
                    except ValueError:
                        bad += 1
                        continue
                    b = int(k * dt / T + 1e-9)
                    if b != bin_i and nacc:
                        flush_bin()
                        acc, nacc = 0.0, 0
                    bin_i = b
                    acc += v
                    nacc += 1
                    last = v
                    k += 1
                    win.append(v)
                if not a.quiet and now - t_stat >= 1.0 and win:
                    print('%7.1f s  %5.0f frames/s  %6d rows  mean %+8.3f  min %+8.3f  max %+8.3f%s'
                          % (now - t_start, len(win) / (now - t_stat), rows, sum(win) / len(win), min(win),
                             max(win), '  (%d bad)' % bad if bad else ''), flush=True)
                    win, t_stat = [], now
            if nacc:
                flush_bin()
    finally:
        port.write(b'XAS\r')
        port.close()
    print('saved %d rows (%d frames, %d bad) to %s' % (rows, k, bad, path), flush=True)


if __name__ == '__main__':
    main()
