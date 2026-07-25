# grok-slack-bridge

Grok Build を Slack と連携するブリッジです。

**想定運用:** 公開チャンネルへ投稿 · 長文はメッセージ分割 · DM / @メンション新規なし  
（受け付けるのは **remote 済みスレッドへの返信** と `!cancel` のみ）

> **セキュリティ:** このボットは「Slack → あなたのマシン上の Grok」です。  
> `SLACK_ALLOWED_USERS` は必須です。ツールの無人承認（`--always-approve`）は **オプトイン** です。  
> 許可したユーザーの Slack メッセージが、ホスト上でエージェント実行され得ます。

## 本命: Remote ミラー（PC セッション → Slack）

PC の TUI で作業し、起動時から **同じセッションの原文**が Slack に流れます。

```
PC Grok TUI ──SessionStart (auto remote)──► Slack スレッド
     │                                      │
     │  ターン完了 (Stop hook)                │  通知
     └──── 原文 lastAssistantMessage ───────►│
                                              │
                                   返信 ──────┘──► headless --resume（任意）
```

### セットアップ（一度だけ）

1. [Slack アプリ設定](#slack-側の設定) を完了し `.env` を書く
2. 依存関係とフック:

```bash
cd /path/to/grok-slack-bridge
cp .env.example .env   # トークン・User ID・Channel ID を編集
uv sync
./scripts/install-hooks.sh
```

3. （任意）シェル alias を `~/.zshrc` に追記:

```bash
# リポジトリ直下で実行（重複しなければ追記）
grep -q 'alias grok-remote=' ~/.zshrc 2>/dev/null || \
  echo "alias grok-remote='$(pwd)/scripts/grok-remote'" >> ~/.zshrc
source ~/.zshrc
```

4. Socket Mode ブリッジを常駐（Slack からの返信を受けるため）:

```bash
uv run grok-slack-bridge serve
```

#### フックのアンインストール

```bash
./scripts/uninstall-hooks.sh
# 中身: ~/.grok/hooks/slack-remote-mirror.json を削除
```

Grok を新セッションで開き直すとフック一覧から消えます。  
Slack アプリ・`.env`・`serve`・zsh alias は別途外してください。

```bash
# ~/.zshrc から grok-remote 行を削除してから
source ~/.zshrc
# またはその場だけ
unalias grok-remote
```

### 日常の使い方（起動時から remote）

```bash
grok-remote              # alias 済みなら
./scripts/grok-remote    # リポジトリ直下から
uv run grok-slack-bridge grok

grok-remote --resume
```

`GROK_SLACK_REMOTE=1` 付きで grok が起動し、**SessionStart で自動 remote ON**。  
Slack には短い一行（`📡 remote ON · <session-id> · <cwd>`）だけ立ち、以降は **ターン原文のみ**。

| やり方 | remote が ON になるタイミング |
|--------|------------------------------|
| `grok-remote` / `grok-slack-bridge grok` | 起動時（SessionStart） |
| `.env` で `AUTO_REMOTE=1` | **すべての** grok 起動時 |
| CLI `grok-slack-bridge remote on` | すでに開いている TUI に後から付ける |

```bash
uv run grok-slack-bridge remote status
uv run grok-slack-bridge remote off
```

### 出力

- Stop の **`lastAssistantMessage` 原文**（定型フッターなし）
- 長い応答は **チャットメッセージ分割**のみ
- remote ON 中は **ユーザー発話もそのまま Slack にミラー**（iPhone で会話の文脈を追える）

### Slack での操作

| 操作 | やり方 |
|------|--------|
| 続きを指示 | スレッドに普通に返信（**スレッドオーナーのみ**） |
| 実行中の headless を中断 | **`!cancel`**（このスレッドで `serve` が回した `grok` だけ。TUI は止まらない） |

他の `!` コマンドはありません。cwd / 新規セッションは PC 側（`grok-remote` した場所）で決めます。  
`SLACK_ALLOWED_USERS` にいても、他人の remote スレッドは操作できません。

### 注意

- **TUI を開いたまま** Slack 返信で headless resume すると履歴競合の恐れ → 離席時は TUI を閉じるか、見るだけにする
- Esc 中断したターンは Stop が飛ばないため Slack にも出ません
- フックは fail-open（投稿失敗しても Grok は止まらない）
- Slack から続きを回す場合、無人ツール実行には `.env` で `GROK_EXTRA_ARGS=--always-approve` が必要（意図的なオプトイン）

---

## Slack 側の設定

### 1. アプリ作成

https://api.slack.com/apps → **Create New App** → From scratch

### 2. Socket Mode

- **Socket Mode** を ON
- App-Level Token（scope: **`connections:write`**）→ `SLACK_APP_TOKEN`（`xapp-...`）

### 3. Bot Token Scopes

| Scope | 用途 |
|-------|------|
| `chat:write` | チャンネルへ投稿 |
| `channels:history` | 公開チャンネルのスレッド返信を受信 |
| `reactions:write` | 実行中 ⏳ / 完了 ✅ などのリアクション |

### 4. Event Subscriptions

Enable Events を ON（Socket Mode なので Request URL は不要）:

| Event | 用途 |
|-------|------|
| `message.channels` | 公開チャンネルのメッセージ / スレッド返信 |

### 5. インストール

**Install to Workspace** → Bot Token（`xoxb-...`）を `SLACK_BOT_TOKEN` に

### 6. チャンネル

1. 公開チャンネルを用意
2. ボットを **Add apps** で招待
3. Channel ID（`C...`）を `SLACK_REMOTE_CHANNEL` に

### 7. 自分の User ID

プロフィール → メンバー ID（`U...`）→ `SLACK_ALLOWED_USERS`（**必須**）

---

## `.env` 要点

```bash
SLACK_BOT_TOKEN=xoxb-...
SLACK_APP_TOKEN=xapp-...
SLACK_ALLOWED_USERS=U...          # 必須（空は起動拒否）
SLACK_REMOTE_CHANNEL=C...         # 必須（remote 投稿先）
GROK_BIN=grok
GROK_DEFAULT_CWD=~                # headless 新規の既定 cwd（任意）
# 無人ツール実行が必要なときだけ:
# GROK_EXTRA_ARGS=--always-approve
```

| 変数 | 既定 | 説明 |
|------|------|------|
| `SLACK_ALLOWED_USERS` | （必須） | 操作を許可する Slack ユーザー。空は起動拒否 |
| `GROK_EXTRA_ARGS` | 空 | `--always-approve` はオプトイン |
| `AUTO_REMOTE` | off | すべての grok 起動で remote ON |

状態ファイル: `~/.grok/slack-bridge/mirrors.json`, `sessions.json`（ホーム配下・リポジトリ外）

---

## トラブルシュート

| 症状 | 確認 |
|------|------|
| 起動時 `SLACK_ALLOWED_USERS is required` | `.env` に自分の `U...` を設定 |
| `remote on` で channel エラー | `SLACK_REMOTE_CHANNEL` とボット招待 |
| ターン終わっても Slack に来ない | `./scripts/install-hooks.sh` / 新セッション / `remote status` |
| 返信が無反応 | `serve` 常駐、`message.channels`、allowlist |
| ツールが承認待ちで止まる | 意図的なら `GROK_EXTRA_ARGS=--always-approve` |

---

## 開発

```bash
uv sync
uv run pytest
uv run grok-slack-bridge remote status
```

## License

MIT — see [LICENSE](LICENSE).
