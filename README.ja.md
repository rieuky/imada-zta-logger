# IMADA ZTA フォースゲージを Linux で指定 Hz で記録する

[English](README.md)

> **非公式のツールです。** 株式会社イマダとは関係がありません。IMADA・ZTA は同社の製品名です。
> 使用は自己責任でお願いします（MIT ライセンス、無保証）。

IMADA ZTA シリーズ（今回は ZTA-50N）を USB で Linux につなぎ、好きなサンプリング周波数で CSV に記録するための手順とスクリプトです。

- `imada_log.py`：記録スクリプト（Python 3 と pyserial だけで動きます）
- `99-imada-zta.rules`：挿すだけで使えるようにする udev ルール（任意）

```bash
git clone https://github.com/rieuky/imada-zta-logger.git && cd imada-zta-logger
```

## 仕組み

- ゲージは USB の仮想シリアルポート（CDC-ACM）として見えます。通信設定は 19200 bps・8N1 です。
- コマンドは大文字の ASCII 文字列の後ろに CR を付けて送ります。ZTA 取扱説明書の「Command Table (RS232C & USB communication)」に載っています。

  | コマンド | 内容 |
  |---|---|
  | `XAG` | 連続出力を開始（2000 回/秒） |
  | `XAg` | 連続出力を開始（10 回/秒） |
  | `XAS` | 連続出力を停止 |
  | `XAR` | 1 回だけ値を返す |

- **連続出力は、電源を入れ直すとオフに戻ります。** そのためスクリプトは、開始時に `XAS` と `XAG` を、終了時に `XAS` を送ります。
- 受け取る 1 行（1 フレーム）は `f+00.00+000000000O30` のような形で、CR で区切られています。スクリプトは先頭の数値（表示単位での力）だけを読みます。符号は ZTA では**引張がマイナス、圧縮がプラス**です。
- 毎秒 2000 フレームを受け取り、指定した Hz に PC 側で間引きます。
  - `--mode mean`（既定）：区間内の平均。ノイズが減ります。
  - `--mode sample`：区間の最後の 1 つ。単純な間引きです。
- 時刻は、2000 フレーム/秒を数えて刻みます。その基準を PC の時計にゆっくり合わせるので、USB で届くまでの揺らぎは入りません。ほかの機器と時刻を比べるときは、PC を NTP で同期しておいてください。

## 1. 準備（初回だけ）

```bash
sudo apt install python3-serial      # または pip install pyserial
```

ゲージの電源を入れて USB でつなぎ、ポートができたか確認します。

```bash
ls -l /dev/serial/by-id/ | grep -i imada
```

`usb-IMADA_IMADA_ZT_Series_…-if00 -> ../../ttyACMx` が出れば OK です。**出ない場合**は、次のどちらかで対処します。

- **ドライバが自動で担当しない場合**：Ubuntu（カーネル 7.0）でこの状態になりました。Raspberry Pi OS では自動で担当しました。`lsusb` に `1412:0100 IMADA` が見えるのにポートがなければ、ID を手で登録します（再起動すると元に戻ります）。
  ```bash
  echo 1412 0100 | sudo tee /sys/bus/usb/drivers/cdc_acm/new_id
  ```
- **Permission denied になる場合**：ポートは `root:dialout` が持ち主です。自分を `dialout` グループに入れて、ログインし直してください。
  ```bash
  sudo usermod -aG dialout $USER
  ```

毎回の手作業を省くには、udev ルールを入れて、ゲージを挿し直します。ドライバへの登録、全ユーザーへの読み書き許可、`/dev/imada` の作成を自動で行います。ただし、このルールはまだ実機で試していません。

```bash
sudo cp 99-imada-zta.rules /etc/udev/rules.d/ && sudo udevadm control --reload
```

## 2. 記録

```bash
python3 imada_log.py --hz 100                                   # 100 Hz、Ctrl-C で終了
python3 imada_log.py --hz 500 --duration 60 --label pull_test   # 500 Hz で 60 秒
python3 imada_log.py --hz 2000 --mode sample --out ~/gauge_logs # 全フレームをそのまま
```

| オプション | 既定 | 内容 |
|---|---|---|
| `--hz` | 100 | 出力の周波数。2000 以下で、2000 を割り切れる値がおすすめ（1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 400, 500, 1000, 2000）。それ以外も使えますが、区間ごとのフレーム数が揃いません |
| `--mode` | mean | `mean`（平均）か `sample`（間引き） |
| `--duration` | 0 | 記録する秒数。0 なら Ctrl-C まで |
| `--port` | 自動 | `/dev/serial/by-id/*IMADA*` を探します。`/dev/ttyACM1` などを直接指定することもできます |
| `--out` / `--label` | `.` / `gauge` | 出力先は `<out>/<日時>_<label>_<hz>hz.csv` |

記録中は、1 秒ごとに受信レート（約 2000 フレーム/秒）と、平均・最小・最大の値を表示します。

出力する CSV の列：

| 列 | 内容 |
|---|---|
| `t` | 区間の中心の UNIX 時刻 [s]（PC の時計） |
| `elapsed` | 最初のフレームからの経過時間 [s] |
| `force` | 力（ゲージの表示単位。引張がマイナス） |
| `n` | 平均したフレームの数（100 Hz なら 20） |

## うまくいかないとき

| 症状 | 対処 |
|---|---|
| `no IMADA gauge under /dev/serial/by-id/` | ケーブルとゲージの電源を確認します。`lsusb` に IMADA が出ているのにポートがなければ、上のドライバ登録をします |
| `Permission denied` | `dialout` グループに入るか、udev ルールを入れます |
| `no data from the gauge` | ゲージを測定画面（力の数値が出ている画面）にします。それでもだめなら電源を入れ直します |
| 定格を超えた | 表示が OVER LOAD になります。定格（ZTA-50N なら 50 N）を超えない範囲で使ってください |

## 確認済みの範囲

- **実機（ZTA-50N）**：Raspberry Pi OS で、`XAG` による連続出力を確認しました（2000.4 フレーム/秒、不正なフレーム 0）。今の `imada_log.py` のもとになった記録スクリプトでの確認です。
- **`imada_log.py` 本体**：ゲージの真似をする仮のシリアル機器で試しました。対象は 100 Hz（平均）、2000 Hz（間引き）、30 Hz で、値・フレーム数・時刻の刻み、終了時の `XAS` を確認しています。実機ではまだ動かしていません。
- **udev ルール**：まだ試していません。
