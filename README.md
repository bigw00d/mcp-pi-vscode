# mcp-pi-vscode

Claude アプリから、ラズパイのツールを呼び出せる自作 MCP サーバーと、その開発環境です。

## 使用例

Windows からラズパイの共有フォルダ（`S:`）に `memo.txt` を置き、Claude のチャットで次のように頼みます。

> mcp-pi の共有フォルダにある memo.txt を要約して

Claude が mcp-pi のツールでファイルを読み、要約を返します。スマートフォンの Claude アプリからも使えます。

## 構成

```
Claude アプリ ── Anthropic のクラウド ── Tailscale Funnel ── Raspberry Pi 4B（MCP サーバー）
                                                                  ▲
                                      Windows PC（VS Code Remote - SSH ＋ Claude Code）
```

## 主な機能

- 共有フォルダ（Samba）のファイル一覧・テキストファイルの読み取り
- ラズパイ内の OAuth 認可サーバー（Claude 専用クライアント、PKCE 必須）

## はじめかた

構築手順は **[docs/SETUP.md](docs/SETUP.md)** を参照してください。OS の書き込みから、MCP サーバーの公開、Claude へのコネクタ登録、VS Code と Claude Code の開発環境、ふだんの開発の流れまでを順に説明しています。

必要なもの（詳細は [docs/SETUP.md の 0-2](docs/SETUP.md#0-2-用意するもの)）：

- Raspberry Pi 4 Model B（メモリ 4GB 以上）
- Windows PC
- Claude（Pro 以上）、Tailscale、GitHub のアカウント

## ファイル構成

| ファイル | 内容 |
|---|---|
| [docs/SETUP.md](docs/SETUP.md) | 構築手順書 |
| `server.py` | MCP サーバー本体 |
| `auth_provider.py` | 自作の OAuth 認可サーバー |
| `setup_secrets.py` | ログイン用パスワードと Client ID の作成 |
| `requirements.txt` | Python パッケージ |
| [config.env.example](config.env.example) | 環境ごとの設定のひな形 |
| [deploy/](deploy/) | systemd・Samba の設定のひな形 |

各ファイルの詳しい説明は [docs/SETUP.md の付録 A](docs/SETUP.md#付録-a-リポジトリのファイル構成) を参照してください。

## 注意

- `secrets.env`・`config.env`・`state/` は秘密情報や環境ごとの設定なので、コミットしないでください（`.gitignore` で除外しています）。
- 認証の設定が終わるまで、Tailscale Funnel で公開しないでください。
