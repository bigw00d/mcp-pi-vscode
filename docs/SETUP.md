# mcp-pi 開発環境構築手順（Raspberry Pi 4B ＋ VS Code Remote - SSH ＋ Claude Code）

この手順書は、GitHub のリポジトリ（この手順書と同じリポジトリ）を使って、各開発者が自分の Raspberry Pi 4B に mcp-pi（OAuth 認証付きの自作 MCP サーバー）と、VS Code からの開発環境を構築するためのものです。

---

## 0. はじめに

### 0-1. 構成

![構成図](images/architecture.png)

```
[Claude アプリ（デスクトップ / スマートフォン）]
        │ 会話
[Anthropic のクラウド]
        │ HTTPS / MCP（Streamable HTTP）
[Tailscale Funnel]  https://mcp-pi.<tailnet名>.ts.net/mcp
        │ 中継
[Raspberry Pi 4B（mcp-pi）]
  ├─ ~/mcp-server       MCP サーバー（Python / mcp 2.x、127.0.0.1:8000、OAuth 認証付き）
  │                      ← ソースの作業コピー（GitHub から clone）
  ├─ ~/shared           共有フォルダ（Samba で Windows PC と共有。MCP ツールが読む場所）
  ├─ ~/.vscode-server   VS Code Server と Claude Code 拡張（ラズパイ上で動く）
  └─ ~/.claude          Claude Code のサインイン情報・設定
        ▲
        │ SSH（鍵認証）
[Windows PC]  VS Code（Remote - SSH） ← 画面とキーボードの役割

[GitHub]  ソースの正本（ラズパイから push / pull）
```

| 場所 | 役割 |
|---|---|
| Windows PC | OS の書き込み、VS Code（Remote - SSH）でラズパイに接続して開発 |
| ラズパイ | ソースの作業コピー・実行環境・Claude Code の実行場所 |
| GitHub | ソースの正本・バックアップ |

ソースをラズパイに置くのは、カメラ・GPIO・systemd・Tailscale など、ラズパイ上でしか確認できないものがあるためです。

### 0-2. 用意するもの

| 項目 | 条件 |
|---|---|
| Raspberry Pi 4 Model B | **メモリ 4GB 以上**（Claude Code の動作条件。2GB モデルは不可） |
| microSD | 32GB 程度 |
| 電源 | 公式 USB-C 電源（5V/3A） |
| LAN ケーブル | 有線 LAN で使用する（Wi-Fi は無効化する） |
| microSD カードリーダー | 書き込み中に切断されない安定したもの（13-1 参照） |
| Windows PC | Windows 10/11（OpenSSH クライアント入り） |
| Claude のアカウント | **Pro 以上**（Claude Code とカスタムコネクタを使うため） |
| Tailscale のアカウント | 個人用（Personal プラン・無料）。開発者ごとに自分のアカウントを使う |
| GitHub のアカウント | このリポジトリにアクセスできること |

### 0-3. この手順書の表記

- 各手順の見出しに、**どこで操作するか**を書いています。
  - 【Windows PC】… Windows の PowerShell（**管理者ではない**通常の PowerShell。管理者が必要なときはその旨を書きます）
  - 【ラズパイ】… Windows から `ssh mcp-pi` で接続したラズパイのターミナル（10章で VS Code を設定したあとは VS Code のターミナルでも可）
- 次の値は例です。**自分の環境の値に置き換えて**ください。

| 項目 | この手順書での例 | 決め方 |
|---|---|---|
| ラズパイのホスト名 | `mcp-pi` | そのままでよい |
| ラズパイのユーザー名 | `mcpdev` | 好きな名前（`pi` は避ける） |
| ラズパイの LAN の IP アドレス | `192.168.1.50` | ルーターの DHCP 固定割当で決める |
| LAN のネットワーク | `192.168.1.0/24` | 自宅・社内の LAN に合わせる |
| tailnet 名 | `tailxxxxxx.ts.net` | Tailscale が自動で付ける（5章で確認） |
| 公開 URL | `https://mcp-pi.tailxxxxxx.ts.net/mcp` | 上の tailnet 名から決まる |
| リポジトリの URL | `git@github.com:<organization>/mcp-pi-vscode.git` | 管理者に確認 |
| Windows のドライブ文字 | `S:` | 空いている文字を使う |

ラズパイ上のコマンドは、ユーザー名に関係なく動くように `~`（ホームフォルダ）や `$USER` を使っています。

### 0-4. パスワード・鍵の一覧（値はどこにも書かない）

| 種類 | 作成する場所 | 使う場面 |
|---|---|---|
| SSH 鍵のパスフレーズ（Windows 用） | 【Windows PC】`ssh-keygen` | Windows からラズパイに SSH 接続するとき |
| ラズパイのユーザーのパスワード | Raspberry Pi Imager | `sudo` を実行するとき |
| SSH 鍵のパスフレーズ（GitHub 用） | 【ラズパイ】`ssh-keygen` | ラズパイから GitHub に push するとき |
| Samba のパスワード | 【ラズパイ】`sudo smbpasswd -a` | Windows から共有フォルダに接続するとき |
| **MCP のログイン用パスワード** | 【ラズパイ】`setup_secrets.py` | Claude からコネクタに「接続」するときのログイン画面 |
| OAuth Client ID | `setup_secrets.py` が表示 | Claude のカスタムコネクタ登録（秘密情報ではない） |

パスワードはどれも別のものにしてください。打ち間違いのときは、どのパスワードを聞かれているかをまず確認します（13-7 参照）。

### 0-5. 守ること

- `secrets.env`・`config.env`・`state/` は **git に入れない**（`.gitignore` で除外済み。消さないこと）
- `secrets.env` は開かない（パスワードのハッシュが入っている。画面共有やスクリーンショットへの写り込みも避ける）
- `sudo` のパスワードは Claude Code に渡さない。`sudo` が必要な作業は自分でターミナルから実行する
- **1台のラズパイを2台の PC から同時に開いて編集しない**（同じファイルを別々に書き換えて衝突するため）
- 席を離れるときは Windows を **Windows キー + L** でロックする（ssh-agent でパスフレーズなしでラズパイに入れるため）
- **認証の設定が終わるまで Funnel で公開しない**（公開直後から自動スキャナーが来るため。13-10 参照）

---

## 1. OS の書き込み

### 1-1. SSH 鍵を作る【Windows PC】

既存の鍵がないか確認します。

```powershell
Test-Path $env:USERPROFILE\.ssh\id_ed25519
```

`False` なら作ります（保存先はそのまま Enter、パスフレーズを2回入力）。`True` なら既存の鍵を使うので、作らずに次へ進みます。

```powershell
ssh-keygen -t ed25519 -C "mcp-pi"
```

公開鍵をクリップボードにコピーします（1-3 で貼り付ける）。

```powershell
Get-Content $env:USERPROFILE\.ssh\id_ed25519.pub | Set-Clipboard
```

### 1-2. Raspberry Pi Imager をインストール【Windows PC】

```powershell
winget install --id RaspberryPiFoundation.RaspberryPiImager -e
```

- 起動時にアップデートの案内が出たら更新する
- Imager は**管理者として実行**する（スタートメニューで右クリック →「管理者として実行」）

### 1-3. Imager の設定【Windows PC】

| 項目 | 設定 |
|---|---|
| デバイス | Raspberry Pi 4 |
| OS | Raspberry Pi OS (other) → **Raspberry Pi OS Lite (64-bit)** |
| ストレージ | microSD（**容量を見て、PC 本体のディスクと間違えないこと**） |
| ホスト名 | `mcp-pi` |
| Localisation | Capital city / Time zone / キーボードを自分の環境に合わせる（例：Tokyo (Japan) / Asia/Tokyo / jp） |
| ユーザー | `mcpdev`（例）＋強いパスワード（`pi` は避ける） |
| Wi-Fi | **空欄にする**（PC の Wi-Fi 情報が自動で入っていたら消す） |
| SSH | 有効化 → **Use public key authentication** → 1-1 でコピーした公開鍵を貼り付け |
| Raspberry Pi Connect | オフ |

→「WRITE」で書き込みます。

- 「SKIP CUSTOMISATION」は押さない（ユーザーや SSH の設定まで飛ばしてしまうため）

### 1-4. 起動

1. microSD をラズパイに挿す
2. LAN ケーブルでルーターに接続
3. 電源を接続し、2〜3分待つ

---

## 2. OS の初期設定

### 2-1. 接続確認【Windows PC】

```powershell
ping -4 mcp-pi.local
```

→ IPv4 アドレス（例：`192.168.1.50`）から応答があれば OK。このアドレスを控えておきます。

### 2-2. SSH の接続先 `mcp-pi` を登録する【Windows PC】

すでに `Host mcp-pi` が登録されていないか確認します。

```powershell
if (Test-Path $env:USERPROFILE\.ssh\config) { Select-String -Path $env:USERPROFILE\.ssh\config -Pattern "Host mcp-pi" }
```

何も表示されなければ登録します（`mcpdev` は 1-3 で決めたユーザー名に置き換える）。

```powershell
Add-Content -Path $env:USERPROFILE\.ssh\config -Value "`nHost mcp-pi`n    HostName mcp-pi.local`n    User mcpdev`n    IdentityFile ~/.ssh/id_ed25519`n"
```

```powershell
Get-Content $env:USERPROFILE\.ssh\config
```

→ 次の4行があれば OK（同じ `Host mcp-pi` が重複していないこと）

```
Host mcp-pi
    HostName mcp-pi.local
    User mcpdev
    IdentityFile ~/.ssh/id_ed25519
```

### 2-3. SSH 接続【Windows PC】

```powershell
ssh mcp-pi
```

- 初回はホスト鍵の確認が出るので `yes`、続けて鍵のパスフレーズを入力
- プロンプトが `mcpdev@mcp-pi:~ $` になれば接続成功。以降の【ラズパイ】の操作はこの画面で行う

### 2-4. OS の更新【ラズパイ】

```bash
sudo apt update
```

```bash
sudo apt full-upgrade -y
```

```bash
sudo reboot
```

1分ほど待ってから、【Windows PC】で `ssh mcp-pi` を実行して接続し直します。

### 2-5. SSH がパスワード認証を拒否しているか確認【ラズパイ】

```bash
sudo sshd -T | grep -E "passwordauthentication|pubkeyauthentication"
```

→ `pubkeyauthentication yes` / `passwordauthentication no`

### 2-6. Wi-Fi と Bluetooth を無効化【ラズパイ】

```bash
printf '\n# Disable Wi-Fi and Bluetooth (wired LAN only)\ndtoverlay=disable-wifi\ndtoverlay=disable-bt\n' | sudo tee -a /boot/firmware/config.txt
```

```bash
tail -n 5 /boot/firmware/config.txt
```

```bash
sudo systemctl disable --now bluetooth
```

```bash
sudo reboot
```

接続し直して確認します。

```bash
ip -br link
```

```bash
ls /sys/class/bluetooth 2>/dev/null || echo "Bluetooth: none"
```

→ `lo` と `eth0` だけ、`Bluetooth: none`

### 2-7. ログをメモリに保存（microSD の消耗対策）【ラズパイ】

```bash
sudo mkdir -p /etc/systemd/journald.conf.d
```

```bash
printf '[Journal]\nStorage=volatile\nRuntimeMaxUse=32M\n' | sudo tee /etc/systemd/journald.conf.d/volatile.conf
```

```bash
sudo systemctl restart systemd-journald
```

```bash
sudo rm -rf /var/log/journal
```

```bash
journalctl --disk-usage
```

### 2-8. IP アドレスを固定【ルーターの管理画面】

ラズパイの MAC アドレスを確認します【ラズパイ】。

```bash
cat /sys/class/net/eth0/address
```

ルーターの管理画面の「DHCP 固定割当」（名称は機種によって異なる）で、この MAC アドレスに 2-1 で控えた IP アドレス（例：`192.168.1.50`）を割り当てます。

---

## 3. git とリポジトリの取得

### 3-1. git をインストール【ラズパイ】

Raspberry Pi OS Lite には git が入っていません。

```bash
sudo apt install -y git
```

```bash
git --version
```

### 3-2. GitHub 用の SSH 鍵を作る【ラズパイ】

Windows の秘密鍵はラズパイにコピーせず、ラズパイ専用の鍵を作ります（保存先は指定どおり、パスフレーズを2回入力）。

```bash
ssh-keygen -t ed25519 -C "mcp-pi-github" -f ~/.ssh/id_ed25519_github
```

GitHub への接続にこの鍵を使うように設定します。

```bash
printf 'Host github.com\n    IdentityFile ~/.ssh/id_ed25519_github\n    IdentitiesOnly yes\n' >> ~/.ssh/config && chmod 600 ~/.ssh/config
```

公開鍵を表示します。

```bash
cat ~/.ssh/id_ed25519_github.pub
```

表示された1行（`ssh-ed25519 AAAA… mcp-pi-github`）を、Windows のブラウザで GitHub の **Settings → SSH and GPG keys → New SSH key** に貼り付けて登録します（Title は `mcp-pi` など）。

接続を確認します。

```bash
ssh -T git@github.com
```

- 初回はホスト鍵の確認が出る。表示された指紋が GitHub のドキュメント「GitHub's SSH key fingerprints」に載っているものと一致すれば `yes`
- `Hi <GitHub のユーザー名>! You've successfully authenticated...` と出れば OK

### 3-3. リポジトリを取得する【ラズパイ】

```bash
git clone git@github.com:<organization>/mcp-pi-vscode.git ~/mcp-server
```

```bash
chmod 700 ~/mcp-server
```

```bash
ls -la ~/mcp-server
```

→ `server.py`、`auth_provider.py`、`setup_secrets.py`、`requirements.txt`、`config.env.example`、`deploy/`、`docs/` があれば OK

### 3-4. コミットに使う名前とメールを設定する【ラズパイ】

このリポジトリだけに、自分の名前とメールアドレスを設定します。

```bash
cd ~/mcp-server
```

```bash
git config user.name "Your Name"
```

```bash
git config user.email "you@example.com"
```

---

## 4. 共有フォルダ（Samba）

MCP のツール（`list_shared_files` / `read_shared_file`）は、この共有フォルダのファイルを読みます。Windows からファイルを置けるように Samba で共有します。

### 4-1. フォルダを作り、Samba をインストール【ラズパイ】

```bash
mkdir -p ~/shared && chmod 750 ~/shared
```

```bash
sudo apt install -y samba
```

```bash
sudo cp /etc/samba/smb.conf /etc/samba/smb.conf.orig
```

### 4-2. smb.conf を作る【ラズパイ】

リポジトリのテンプレートから作ります。`192.168.1.0/24` は自分の LAN のネットワークに置き換えてください。

```bash
sed -e "s#__USER__#$USER#g" -e "s#__LAN_CIDR__#192.168.1.0/24#g" ~/mcp-server/deploy/smb.conf.template | sudo tee /etc/samba/smb.conf > /dev/null
```

```bash
testparm -s
```

→ エラーがなく、`[shared]` の `path` が `/home/mcpdev/shared`（自分のユーザー名）になっていれば OK

Samba のパスワードを設定します（ラズパイのログインパスワードとは別のものにする）。

```bash
sudo smbpasswd -a $USER
```

```bash
sudo systemctl restart smbd
```

```bash
sudo systemctl disable --now nmbd
```

### 4-3. 一緒に入った不要なサービスを止める【ラズパイ】

```bash
sudo systemctl disable --now samba-ad-dc winbind
```

```bash
sudo systemctl mask samba-ad-dc winbind
```

```bash
systemctl is-active smbd nmbd samba-ad-dc winbind
```

```bash
sudo ss -tlnp | grep smbd
```

→ smbd だけ `active`、待ち受けは `<ラズパイの IP>:445` と `127.0.0.1:445`（と `[::1]:445`）のみ

### 4-4. Windows から接続【Windows PC】

`S:` が使われていないか確認します。

```powershell
Get-PSDrive -PSProvider FileSystem
```

`S` がなければ接続します（IP アドレスとユーザー名は自分のものに置き換え、Samba のパスワードを入力）。`S` が使われていたら、空いている文字（`R:` など）に置き換えます。

```powershell
net use S: \\192.168.1.50\shared /user:mcpdev /persistent:yes
```

テスト用のファイルを置きます。

```powershell
Set-Content -Path S:\test.txt -Value "ラズパイ共有フォルダのテストです" -Encoding utf8
```

確認【ラズパイ】：

```bash
cat ~/shared/test.txt
```

```bash
file ~/shared/test.txt
```

→ 文字化けがなければ OK（UTF-8（BOM 付き）・CRLF になる。BOM と CRLF は MCP サーバー側で取り除く）

---

## 5. Tailscale【ラズパイ】

### 5-1. インストールとログイン

```bash
curl -fsSL https://pkgs.tailscale.com/stable/debian/trixie.noarmor.gpg | sudo tee /usr/share/keyrings/tailscale-archive-keyring.gpg > /dev/null
```

```bash
curl -fsSL https://pkgs.tailscale.com/stable/debian/trixie.tailscale-keyring.list | sudo tee /etc/apt/sources.list.d/tailscale.list
```

```bash
sudo apt update && sudo apt install -y tailscale
```

```bash
sudo tailscale up
```

表示された URL を Windows のブラウザで開き、**自分の Tailscale アカウント**でログインします。

- 個人の Personal プランで使う場合は、個人のメールアドレス（Gmail など）でログインする（独自ドメインのメールだと業務用扱いになることがあるため）
- 会社で tailnet を用意している場合は、管理者の指示に従う

### 5-2. tailnet 名を確認

```bash
tailscale status
```

```bash
tailscale status --json | grep -m1 '"MagicDNSSuffix"'
```

→ `"MagicDNSSuffix": "tailxxxxxx.ts.net"` の `tailxxxxxx.ts.net` が自分の tailnet 名。公開 URL は `https://mcp-pi.tailxxxxxx.ts.net/mcp` になります。

### 5-3. 鍵の期限切れを止める【Windows PC のブラウザ】

管理画面 `https://login.tailscale.com/admin/machines` で mcp-pi の「…」→ **Disable key expiry**（期限切れで tailnet から外れるのを防ぐ）

---

## 6. MCP サーバー

### 6-1. Python 環境【ラズパイ】

```bash
python3 --version
```

→ 3.13 系であることを確認

```bash
sudo apt install -y python3-venv python3-pip
```

```bash
cd ~/mcp-server
```

```bash
python3 -m venv .venv
```

```bash
.venv/bin/pip install --upgrade pip
```

```bash
.venv/bin/pip install -r requirements.txt
```

```bash
.venv/bin/python -c "import mcp, importlib.metadata as m; from mcp.server.mcpserver import MCPServer; print('mcp', m.version('mcp'), 'OK')"
```

→ `mcp 2.x.x OK`

※ MCP Python SDK v2 では `FastMCP` が `MCPServer`（`from mcp.server.mcpserver import MCPServer`）に変わっています。ネット上の記事は v1 のものが多いので注意してください。

### 6-2. 自分の環境の設定ファイル（config.env）を作る【ラズパイ】

```bash
cd ~/mcp-server
```

```bash
cp config.env.example config.env && chmod 600 config.env
```

5-2 で確認した tailnet 名と、自分のユーザー名を入れます（`tailxxxxxx.ts.net` を置き換える）。

```bash
sed -i -e "s#__TAILNET__#tailxxxxxx.ts.net#g" -e "s#__USER__#$USER#g" config.env
```

```bash
cat config.env
```

→ `MCP_PUBLIC_URL=https://mcp-pi.tailxxxxxx.ts.net`、`MCP_SHARED_DIR=/home/mcpdev/shared` のように、自分の値になっていれば OK

### 6-3. ログイン用パスワードを設定する【ラズパイ】

```bash
cd ~/mcp-server && .venv/bin/python setup_secrets.py
```

- 12文字以上のパスワードを2回入力
- 表示された `OAuth Client ID: mcp-pi-xxxxxxxxxxxxxxxx` を控える（9章で使う）
- `secrets.env`（mode 600）が作られる。**開かない・git に入れない**
- あとでパスワードを変えるとき：`.venv/bin/python setup_secrets.py --force`（Client ID も変わるので、Claude のコネクタも削除して登録し直す）

### 6-4. ローカルで確認する【ラズパイ】

設定を読み込んで、サーバーを起動します。

```bash
cd ~/mcp-server && set -a && . ./config.env && set +a && .venv/bin/python server.py
```

【Windows PC】でもう1つ PowerShell を開き、`ssh mcp-pi` で接続して次を実行します。

```bash
curl -s -o /dev/null -w "%{http_code}\n" -X POST http://127.0.0.1:8000/mcp
```

→ `401`（認証なしのアクセスが拒否される）

```bash
curl -s http://127.0.0.1:8000/.well-known/oauth-authorization-server; echo
```

→ `"issuer"` が `https://mcp-pi.tailxxxxxx.ts.net`（自分の tailnet 名）

確認できたら、サーバーを起動した画面で **Ctrl+C** で止めます。止まらないときは **Ctrl+\\**（13-11 参照）。

---

## 7. Tailscale Funnel で公開【ラズパイ】

```bash
sudo tailscale funnel --bg 8000
```

- 初回は表示された URL を Windows のブラウザで開き、Funnel を有効にする（Enable）→ もう一度同じコマンドを実行
- `--bg` なので再起動後も設定が残る

```bash
tailscale funnel status
```

公開した状態での確認は、8章でサーバーを自動起動にしてから行います。

---

## 8. 自動起動（systemd）【ラズパイ】

リポジトリのテンプレートからサービスファイルを作ります。

```bash
sed -e "s#__USER__#$USER#g" ~/mcp-server/deploy/mcp-pi.service.template | sudo tee /etc/systemd/system/mcp-pi.service > /dev/null
```

```bash
cat /etc/systemd/system/mcp-pi.service
```

→ `User=`、`WorkingDirectory=` などが自分のユーザー名になっていれば OK

```bash
sudo systemctl daemon-reload
```

```bash
sudo systemctl enable --now mcp-pi
```

```bash
systemctl status mcp-pi --no-pager
```

→ `active (running)`

公開 URL での確認【Windows PC】（`tailxxxxxx.ts.net` を自分の tailnet 名に置き換える）：

```powershell
curl.exe -s -o NUL -w "%{http_code}`n" -X POST https://mcp-pi.tailxxxxxx.ts.net/mcp
```

```powershell
curl.exe -s https://mcp-pi.tailxxxxxx.ts.net/.well-known/oauth-protected-resource/mcp
```

→ `401` と `"resource":"https://mcp-pi.tailxxxxxx.ts.net/mcp"`

再起動テスト【ラズパイ】：

```bash
sudo reboot
```

接続し直して確認します。

```bash
systemctl is-active mcp-pi tailscaled && tailscale funnel status
```

→ `active` ×2、`(Funnel on)`

---

## 9. Claude にカスタムコネクタを登録【Windows の Claude デスクトップアプリ】

「設定」→「コネクタ」→「カスタムコネクタを追加」

| 項目 | 入力 |
|---|---|
| サーバー URL | `https://mcp-pi.tailxxxxxx.ts.net/mcp`（自分の tailnet 名） |
| 名前 | `mcp-pi` |
| サインイン方法 | OAuth（自動で「検出済み」になる） |
| OAuth クライアント | 独自の OAuth クライアント |
| クライアント ID | 6-3 で控えた ID |
| クライアントシークレット | **空欄** |

→「追加」→「接続」→ ブラウザで `https://mcp-pi.tailxxxxxx.ts.net/login?...` が開く → MCP のログイン用パスワードを入力 →「許可する」→「mcp-pi に接続しました。」

- 一覧で「無効」の欄にあったら有効にする
- 登録はアカウント単位なので、スマートフォンの Claude アプリからも使える（追加はデスクトップから行う）
- Claude のチャットで「mcp-pi の共有フォルダのファイル一覧を見せて」と頼み、4-4 で置いた `test.txt` が表示されれば完了

---

## 10. VS Code ＋ Claude Code の開発環境

### 10-1. ssh-agent を自動起動にする【Windows PC・管理者の PowerShell】

```powershell
Get-Service ssh-agent | Set-Service -StartupType Automatic
```

```powershell
Start-Service ssh-agent
```

```powershell
Get-Service ssh-agent
```

→ `Running`

### 10-2. 鍵を ssh-agent に登録する【Windows PC・通常の PowerShell】

```powershell
ssh-add $env:USERPROFILE\.ssh\id_ed25519
```

→ `Identity added: …`

```powershell
ssh mcp-pi "hostname"
```

→ パスフレーズを聞かれずに `mcp-pi`

- Windows の ssh-agent は登録した鍵をユーザーごとに暗号化して保存するので、PC を再起動しても登録は残る
- 確認：`ssh-add -l`
- 元に戻す（毎回パスフレーズを入力する方式に戻す）：`ssh-add -d $env:USERPROFILE\.ssh\id_ed25519`

### 10-3. VS Code と Remote - SSH 拡張【Windows PC】

VS Code の確認：

```powershell
code --version
```

なければインストールし、PowerShell を開き直します。

```powershell
winget install -e --id Microsoft.VisualStudioCode
```

Remote - SSH 拡張：

```powershell
code --install-extension ms-vscode-remote.remote-ssh
```

→ `remote-ssh`、`remote-ssh-edit`、`remote-explorer` の3つが入る（`DeprecationWarning: url.parse()` の表示は無視してよい）

### 10-4. VS Code からラズパイに接続する【Windows PC の VS Code】

1. VS Code を起動
2. **Ctrl+Shift+P** →「**Remote-SSH: Connect to Host...**」→ **mcp-pi**
3. 接続先の OS を聞かれたら **Linux**
   - 初回は「Downloading VS Code Server...」と表示され、ラズパイの `~/.vscode-server` に部品が入る（1〜数分）
4. 左下に「**SSH: mcp-pi**」と表示されれば接続成功
5. **File** →「**Open Folder...**」→ `/home/mcpdev/mcp-server/`（自分のユーザー名）→「**OK**」
6. 「Do you trust the authors…?」→「**Yes, I trust the authors**」

画面の注意：

- 右上の「Sign In」は VS Code（GitHub / Microsoft）のサインインで、Claude Code とは無関係
- 中央の「Open Chat」は GitHub Copilot のチャットで、Claude Code ではない
- エクスプローラーの `secrets.env` はクリックしない

### 10-5. Claude Code 拡張をインストールする【Windows PC の VS Code（SSH: mcp-pi）】

1. **Ctrl+Shift+X**（拡張機能）→ `Claude Code` で検索
2. 発行元が **Anthropic**（認証済みのチェック付き）の「**Claude Code for VS Code**」を選ぶ
3. 「**Install in SSH: mcp-pi**」（または「Install」）
4. 「This extension is enabled in the Remote Extension Host」と表示される＝**ラズパイ側で動いている**
5. 右上に Claude のアイコンが表示される

### 10-6. サインイン【Windows PC の VS Code（SSH: mcp-pi）】

1. Claude のアイコンを押してパネルを開く
2. **Claude アカウント（Claude.ai Subscription）**を選ぶ（Anthropic Console＝API 従量課金の方は選ばない）
3. ブラウザでログインして **Authorize**
4. パネルに使用量や「New session」が表示されればサインイン済み
5. 「localhost に接続できません」となった場合は、パネルに表示されたログイン用 URL をブラウザで開き、表示されたコードをパネルに貼り付ける

サインイン情報はラズパイの `~/.claude` に保存されます。パネルの「**Local**」は拡張が動いている場所＝**ラズパイ**のことです。

### 10-7. 権限モード

入力欄右下のモード表示を押して選びます（Shift+Tab でも切り替え可）。最初から Auto になっていることがあるので、必ず確認してください。

| モード | 動き | 方針 |
|---|---|---|
| **Manual** | 編集やほとんどのコマンドの前に毎回確認 | **最初はこれ** |
| Accept edits | ファイルの編集・削除は確認なし | 慣れてから |
| Plan | 調べて計画を見せ、承認後に編集 | 大きな変更のとき |
| Auto | 危険が低いと判断したものは確認なし | 当面使わない |

許可の判断の目安：

| 許可してよい | 許可しない |
|---|---|
| コードの編集 | `secrets.env` を開く・読む |
| `git status` / `git diff` / `git add` / `git commit` / `git log` | `sudo` を使うもの |
| venv の Python でのテスト実行 | `rm -rf` などの削除 |
| | `git push`（自分で実行する） |

---

## 11. ふだんの開発の流れ

| 段階 | 場所 | 操作 |
|---|---|---|
| 1. 最新を取得 | 【ラズパイ】VS Code のターミナル（**Ctrl+@**） | `git switch main && git pull` |
| 2. ブランチを作る | 同上 | `git switch -c feature/<内容>` |
| 3. 開発 | 【Windows PC の VS Code（SSH: mcp-pi）】＋ Claude Code | `~/mcp-server` を直接編集・実行 |
| 4. 反映 | 【ラズパイ】VS Code のターミナル | `sudo systemctl restart mcp-pi`（自分で実行） |
| 5. 確認 | 【ラズパイ】と Claude アプリ | `journalctl -u mcp-pi -f` を見ながら、Claude のチャットで mcp-pi のツールを呼ぶ |
| 6. 記録 | 【ラズパイ】 | 区切りのよいところで Claude Code にコミットを依頼（または `git add` / `git commit`） |
| 7. 共有 | 【ラズパイ】VS Code のターミナル | `git push -u origin feature/<内容>`（GitHub 用鍵のパスフレーズを入力）→ GitHub でプルリクエスト |

- push の前に `git status` で、`secrets.env`・`config.env`・`state/` が含まれていないことを確認する
- `requirements.txt` が更新されたときは、pull のあとに `.venv/bin/pip install -r requirements.txt` を実行してから再起動する
- `deploy/` のテンプレートが更新されたときは、4-2 や 8章のコマンドで作り直す
- `config.env.example` に新しい設定が増えたときは、自分の `config.env` にも同じ行を追加する（`config.env` は git で管理していないので、pull しても更新されない）。差分は次のコマンドで確認できる

  ```bash
  cd ~/mcp-server && diff <(grep -o '^[A-Z_]*=' config.env.example | sort) <(grep -o '^[A-Z_]*=' config.env | sort)
  ```

  → 何も表示されなければ、設定の項目はそろっている
- Claude Code の使用量（5時間の枠と7日間の枠）はパネル上部に表示される

---

## 12. 運用メモ【ラズパイ】

| やりたいこと | コマンド |
|---|---|
| サーバーの状態 | `systemctl status mcp-pi --no-pager` |
| ログを見る | `journalctl -u mcp-pi -f`（Ctrl+C で抜ける） |
| サーバーの再起動（コード変更後など） | `sudo systemctl restart mcp-pi` |
| サーバーの停止 | `sudo systemctl stop mcp-pi` |
| Funnel の状態 | `tailscale funnel status` |
| 公開を止める | `sudo tailscale funnel --https=443 off` |
| 公開を再開 | `sudo tailscale funnel --bg 8000` |
| OS の更新 | `sudo apt update && sudo apt full-upgrade -y` |
| 全トークンを無効化（強制ログアウト） | `sudo systemctl stop mcp-pi && rm ~/mcp-server/state/tokens.json && sudo systemctl start mcp-pi` |

### 別の Windows PC からも開発したいとき

ラズパイはパスワード認証を無効にしているので、鍵が登録されていない PC からは入れません（`Permission denied (publickey)`）。秘密鍵を PC 間でコピーせず、PC ごとに鍵を作って公開鍵だけを登録します。

1. 【追加する PC】1-1 と同じ手順で鍵を作る（コメントは `-C "mcp-pi-pc2"` など区別できるものにする）
2. 【追加する PC】公開鍵を共有フォルダに置く（ドライブ文字を使わずに接続する）

   ```powershell
   net use \\192.168.1.50\shared /user:mcpdev
   ```

   ```powershell
   Copy-Item $env:USERPROFILE\.ssh\id_ed25519.pub \\192.168.1.50\shared\pc2.pub
   ```

3. 【すでに入れる PC】公開鍵をラズパイに追加する

   ```powershell
   ssh mcp-pi "cat ~/shared/pc2.pub >> ~/.ssh/authorized_keys && rm ~/shared/pc2.pub && tail -n 2 ~/.ssh/authorized_keys"
   ```

4. 【追加する PC】2-2・10-1〜10-4 を行う。Claude Code 拡張とサインイン情報はラズパイ側にあるので入れ直す必要はない
5. 2台から同時に開かないこと（片方のウィンドウを閉じてから接続する）

外したいとき【すでに入れる PC】：

```powershell
ssh mcp-pi "sed -i '/mcp-pi-pc2$/d' ~/.ssh/authorized_keys && cat ~/.ssh/authorized_keys"
```

---

## 13. つまずきやすい点と対処

### 13-1. Imager で書き込みエラー（Error writing to storage device）
- 書き込み開始直後に失敗し、Windows の USB 切断音が鳴る場合は、カードリーダーが書き込み中に切断されている。**カードリーダーを交換する**
- ディスクを消去するとき（diskpart など）は、番号（PC 本体のディスクか microSD か）を必ず確認する

### 13-2. ping で IPv6（fe80::…）が返ってくる
- 問題なし。IPv4 は `ping -4 mcp-pi.local` で確認する

### 13-3. 再起動直後に `mcp-pi.local` が解決できない
- 「そのようなホストは不明です」（文字化けして表示されることがある）
- 起動完了前で mDNS が準備できていないだけ。1分ほど待つか、IP アドレスで `ssh mcpdev@192.168.1.50` と接続する

### 13-4. 別の PC から `Permission denied (publickey)`
- その PC の鍵がラズパイに登録されていない（設定どおりの正常な動き）。12章「別の Windows PC からも開発したいとき」を参照

### 13-5. `net use` で「システム エラー 85」
- そのドライブ文字がすでに使われている。空いている文字を使うか、ドライブ文字なしで `net use \\<IP>\shared /user:<ユーザー名>` と接続する

### 13-6. `net use` で「システム エラー 86」
- Samba のパスワードの入力ミス。分からなくなったら【ラズパイ】で `sudo smbpasswd $USER` を実行して設定し直す

### 13-7. sudo の「Sorry, try again.」
- ラズパイのユーザーのパスワードの打ち間違い。3回間違えるとコマンドが中断される
- MCP のログイン用パスワードや Samba のパスワードと混同しやすい（0-4 参照）

### 13-8. ヒアドキュメントや長いコマンドを貼り付けると画面の表示が崩れる
- 実際のファイルは正しく書かれていることが多い。`cat ファイル名` や `testparm -s` で中身を確認する

### 13-9. 「許可する」を押しても何も起きない（コネクタのログイン画面）
- ログイン画面のセキュリティヘッダー（CSP）の `form-action` が、claude.ai への転送をブロックしている可能性がある
- `auth_provider.py` の `form-action` に `https://claude.ai https://claude.com` が含まれているか確認する（リポジトリでは対処済み）

### 13-10. Funnel を有効にした直後から大量の不審なアクセスが来る
- `/.env`、`/.git/config`、`/wp-admin/...` などへのアクセスがログに出る
- HTTPS 証明書が Certificate Transparency ログ（公開台帳）に載るため、自動スキャナーがすぐに来る。404 か 401 で返っていれば防げている
- 送信元が `127.0.0.1` に見えるのは、Funnel がラズパイ内で中継しているため

### 13-11. Ctrl+C でサーバーが止まらない
- 「Waiting for connections to close.」で止まる（Claude 側が接続を開いたままのため）
- **Ctrl+\\**（SIGQUIT）で強制終了するか、別の SSH から `pkill -f "python server.py"` を実行する
- systemd では `TimeoutStopSec=10` で、10秒後に強制終了される

### 13-12. ツールでエラーになっても理由が表示されない
- 共有フォルダ外のパスなどを拒否したときは「Error executing tool …」とだけ表示される（SDK の仕様。安全上は好都合）。理由は `journalctl -u mcp-pi -f` で確認する

### 13-13. サーバーが起動しない（`MCP_PUBLIC_URL is not set` など）
- `server.py` は、設定が足りないときは理由を表示して起動しない。理由は次のコマンドで確認する

  ```bash
  journalctl -u mcp-pi -n 20 --no-pager
  ```

- `MCP_PUBLIC_URL is not set`：`config.env` がない、または読み込まれていない
  - 手動で起動するときは `set -a && . ./config.env && set +a` を先に実行しているか確認する（6-4）
  - systemd では、サービスファイルに `EnvironmentFile=` の行があるか確認する

    ```bash
    grep -n EnvironmentFile /etc/systemd/system/mcp-pi.service
    ```

- `MCP_PUBLIC_URL must look like ...`：URL の末尾に `/mcp` を付けている、または `https://` で始まっていない（6-2 を参照して直す）
- `Shared folder not found`：`MCP_SHARED_DIR` のフォルダがない（4-1 の `mkdir -p ~/shared` を実行する）
- 直したら `sudo systemctl restart mcp-pi` で再起動する

### 13-14. `git push` でパスフレーズを毎回聞かれる
- GitHub 用の鍵にパスフレーズを付けているため（正常）。push は自分でターミナルから実行する

---

## 付録 A. リポジトリのファイル構成

| ファイル | 内容 | git |
|---|---|---|
| `server.py` | MCP サーバー本体（ツール定義、OAuth 設定、Host/Origin の制限、`/login` ルート） | 入れる |
| `auth_provider.py` | 自作の OAuth 認可サーバー（ログイン画面、認可コード、トークン発行・更新・失効） | 入れる |
| `setup_secrets.py` | ログイン用パスワードと Client ID を作るスクリプト | 入れる |
| `requirements.txt` | Python パッケージ | 入れる |
| `config.env.example` | 環境ごとの設定のひな形 | 入れる |
| `deploy/mcp-pi.service.template` | systemd のサービスファイルのひな形 | 入れる |
| `deploy/smb.conf.template` | Samba の設定のひな形 | 入れる |
| `docs/SETUP.md` | この手順書 | 入れる |
| `.gitignore` / `.gitattributes` | 除外設定・改行コード（LF）の設定 | 入れる |
| `config.env` | 自分の環境の設定（6-2 で作る） | **入れない** |
| `secrets.env` | Client ID とパスワードのハッシュ（6-3 で作る） | **入れない** |
| `state/tokens.json` | 発行済みトークンのハッシュ | **入れない** |
| `.venv/` | Python の仮想環境 | **入れない** |

## 付録 B. 認証の仕組み

- 登録済みのクライアントは「Claude 専用」の1つだけ（公開クライアント、PKCE 必須、シークレットなし）
- 戻り先（redirect URI）は `https://claude.ai/api/mcp/auth_callback` と `https://claude.com/api/mcp/auth_callback` のみ
- 動的クライアント登録（DCR）は無効
- `/authorize` → 自作のログイン画面 `/login` → パスワードが正しければ Claude に戻る
- パスワードを5回間違えると15分ロック
- アクセストークン1時間、リフレッシュトークン30日（使うたびに入れ替え）
- トークンは SHA-256 のハッシュ値だけを保存
- 必須スコープ `mcp`、トークンのリソース（`<MCP_PUBLIC_URL>/mcp`）を検証
- MCP エンドポイントは、Host が公開 URL のホスト名と `127.0.0.1` / `localhost` のものだけを受け付ける

## 付録 C. MCP のツール

| ツール | 内容 |
|---|---|
| `list_shared_files(subdir="")` | 共有フォルダのファイル一覧（名前・サイズ・更新日時） |
| `read_shared_file(path)` | テキスト読み取り（.txt/.md/.csv/.log/.json、1MB まで、UTF-8（BOM 可）→ ダメなら cp932） |

- `../` やシンボリックリンクで共有フォルダの外に出るパスは拒否する

## 付録 D. 構成を選んだ理由

| 選んだもの | 理由 |
|---|---|
| Claude アプリのカスタムコネクタ | 日本から利用でき、OAuth 認証付きのリモート MCP サーバーに対応している |
| Tailscale Funnel | 独自ドメインや DNS の移管が不要で、`*.ts.net` の固定 URL と HTTPS 証明書が自動で付く（Cloudflare の Quick Tunnel は再起動のたびに URL が変わるのでコネクタに使えない） |
| ラズパイ内の自作 OAuth サーバー | 外部サービスを増やさずに OAuth で守るため。SDK の組み込み認可サーバー（auth_server_provider）は、SDK のドキュメントでは外部の認可サーバーより非推奨の扱いなので、SDK を更新するときは動作を確認する |
| VS Code の Claude Code 拡張（Remote - SSH） | Claude Code がラズパイ上で動き、ラズパイのファイルを直接読み書きしてコマンドで動作確認できる |
