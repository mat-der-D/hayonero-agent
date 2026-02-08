# おねんねしろBOT (onene-shiro BOT) 仕様書

## 1. 概要

深夜時間帯（0:00〜3:00 JST）に Discord サーバー内で投稿したメンバーに対し、
段階的に強度を増す「寝てください」メッセージをリプライする Discord BOT。

## 2. 機能要件

### 2.1 監視対象

- **チャンネル**: サーバー内の全テキストチャンネル
- **対象時間帯**: 毎日 `QUIET_HOUR_START`〜`QUIET_HOUR_END` JST（デフォルト: 0:00〜3:00）
- **除外対象**: BOT ユーザー（`is_bot` フラグが true のユーザー）および `EXCLUDED_USER_IDS` で指定されたユーザー

### 2.2 返信ロジック

1. 対象時間帯内にメッセージが投稿されたとき、投稿ユーザーの状態を確認する
2. 直前の返信から `CALM_DOWN_TIME_MIN` 分が経過していない場合、何もしない
3. 経過している場合、ユーザーの現在のエスカレーション段階に対応するメッセージを返信する
4. 返信後、ユーザーの最終返信時刻を更新し、次のエスカレーション段階へ進める
5. エスカレーションが最大段階に達した後はその段階のメッセージを繰り返す

### 2.3 エスカレーションメッセージ

- ソースコードにハードコードされた固定リスト（複数メッセージ）
- メッセージは段階を追うごとに表現が強くなる
- 具体的な文言は実装時に定義する

### 2.4 状態リセット

- エスカレーション段階は **毎日 JST 0:00（日付変更時）** に全ユーザー分リセットされる
- リセットはユーザーが翌日の投稿をした時点で遅延評価する（バックグラウンドジョブ不要）
  - 状態の `last_reset_date` と現在の JST 日付を比較し、異なれば段階を 0 にリセット

## 3. 非機能要件

### 3.1 技術スタック

| 層 | 技術 | 役割 |
|----|------|------|
| Discord 接続層 | discord.py (Python) | WebSocket 常駐、メッセージ受信 |
| ロジック層 | Cloud Run (GCP) | 時刻判定・状態管理・返信内容決定 |
| データ層 | Firestore (GCP) | エスカレーション状態の永続化 |
| タイムゾーン | Asia/Tokyo (JST) 固定 | - |

### 3.2 デプロイ構成（VPS + Cloud Run の分離構成）

discord.py の WebSocket 常駐コストを既存 VPS のリソースで吸収し、
GCP 側はリクエスト単位の課金に抑えるアーキテクチャを採用する。

```
Discord
  │ on_message イベント（WebSocket）
  ▼
XServer VPS（薄い常駐プロセス）
  │ HTTP POST /check-message
  │ リクエストボディ: {user_id, channel_id, message_id, timestamp}
  ▼
Cloud Run（ロジック API、スケールゼロ対応）
  │
  ├── Firestore（状態読み書き）
  │
  └── レスポンス: {"message": "はよねろ〜"} または {"noop": true}
  ▼
XServer VPS がレスポンスを受けて Discord に reply を送信
```

**VPS 側の責務（薄く保つ）:**
- Discord WebSocket 接続の維持
- `on_message` イベントを受けて Cloud Run API を HTTP 呼び出し
- レスポンスに従い Discord へ返信（または何もしない）

**Cloud Run 側の責務（ビジネスロジック全般）:**
- 現在時刻が対象時間帯（0:00〜3:00 JST）か判定
- 投稿者が BOT または除外ユーザーか確認
- Firestore からユーザー状態を取得・更新
- 沈黙期間中かの判定
- エスカレーション段階の決定と返信メッセージの選択

**コスト面のメリット:**
- VPS: 既存契約のため追加コストなし
- Cloud Run: 0:00〜3:00 のメッセージ数分だけリクエスト課金（無料枠 200 万リクエスト/月で実質ゼロ）
- Firestore: 無料枠（50,000 読み取り/日・20,000 書き込み/日）で十分

### 3.3 信頼性・可用性

- Firestore による状態の永続化により、BOT 再起動後もエスカレーション段階が維持される

## 4. 環境変数

| 変数名 | 必須 | 説明 | デフォルト |
|--------|------|------|-----------|
| `DISCORD_TOKEN` | ✓ | Discord BOT トークン | - |
| `CALM_DOWN_TIME_MIN` | | 返信後の沈黙時間（分） | `5` |
| `QUIET_HOUR_START` | | 監視開始時刻（JST、0〜23） | `0` |
| `QUIET_HOUR_END` | | 監視終了時刻（JST、1〜24、排他的） | `3` |
| `EXCLUDED_USER_IDS` | | 監視除外するユーザー ID（カンマ区切り） | `""` |
| GCP 認証情報 | ✓ | Firestore アクセス用（Cloud Run では ADC 自動適用） | - |

## 5. データモデル（Firestore）

### コレクション: `user_states`

ドキュメント ID: Discord ユーザー ID（文字列）

| フィールド | 型 | 説明 |
|------------|----|------|
| `escalation_level` | int | 現在のエスカレーション段階（0-indexed） |
| `last_reply_at` | timestamp | 最後に返信した日時（UTC） |
| `last_reset_date` | string | 最後にリセットした JST 日付（例: `"2024-01-15"`） |

## 6. 処理フロー

```
メッセージ受信
    │
    ├─ 投稿者が BOT か？ → Yes → 無視
    │
    ├─ 投稿者が EXCLUDED_USER_IDS に含まれるか？ → Yes → 無視
    │
    ├─ 現在時刻が 0:00〜3:00 JST か？ → No → 無視
    │
    ├─ Firestore からユーザー状態を取得
    │
    ├─ last_reset_date が今日の JST 日付と異なる？
    │       → Yes → escalation_level を 0 にリセット、last_reset_date を更新
    │
    ├─ 現在時刻 - last_reply_at < CALM_DOWN_TIME_MIN 分？
    │       → Yes → 無視（沈黙期間中）
    │
    ├─ messages[escalation_level] を返信
    │
    ├─ last_reply_at を更新
    │
    └─ escalation_level を min(level + 1, max_level) に更新して保存
```

## 7. 管理機能

管理者向けコマンドは不要。設定はすべて環境変数で管理する。

## 8. セキュリティ要件

- BOT トークンは環境変数 `DISCORD_TOKEN` で管理し、コードに直接記述しない
- Firestore アクセスは GCP の Application Default Credentials (ADC) を利用する
- `EXCLUDED_USER_IDS` に管理者などの除外対象ユーザーを設定できる

## 9. 開発・デプロイ構成（想定）

```
/
├── bot/                  # VPS にデプロイする Discord 接続層
│   ├── main.py           # discord.py エントリーポイント
│   └── requirements.txt
├── api/                  # Cloud Run にデプロイするロジック層
│   ├── main.py           # FastAPI (または Flask) エンドポイント
│   ├── messages.py       # エスカレーションメッセージのリスト
│   ├── state.py          # Firestore との状態読み書き
│   ├── requirements.txt
│   └── Dockerfile
└── docs/
    └── SPECIFICATION.md
```
