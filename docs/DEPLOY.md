# デプロイ手順

## 前提条件

- GCP プロジェクトが作成済みであること
- `gcloud` CLI がインストール済みであること
- XServer VPS に SSH でアクセスできること
- Discord Developer Portal で BOT が作成済みで、**Message Content Intent** が有効であること

---

## 1. API のデプロイ（GCP Cloud Run）

### 1.1 GCP の準備

```bash
# プロジェクトを設定
gcloud config set project YOUR_PROJECT_ID

# 必要な API を有効化
gcloud services enable run.googleapis.com firestore.googleapis.com cloudbuild.googleapis.com
```

### 1.2 Firestore の初期化

```bash
# Firestore (Native モード) をデプロイリージョンに作成
gcloud firestore databases create --location=asia-northeast1
```

> Firestore は一度作成するとリージョン変更できないため、Cloud Run と同じリージョン（東京: `asia-northeast1`）を指定します。

### 1.3 Cloud Run へデプロイ

```bash
# api/ ディレクトリに移動
cd api/

# Cloud Run にデプロイ（Dockerfile を使ったソースデプロイ）
gcloud run deploy onene-api \
  --source . \
  --region asia-northeast1 \
  --allow-unauthenticated \
  --set-env-vars "CALM_DOWN_TIME_MIN=5,QUIET_HOUR_START=0,QUIET_HOUR_END=3,EXCLUDED_USER_IDS="
```

> `EXCLUDED_USER_IDS` に除外したいユーザーの Discord ID をカンマ区切りで指定します（例: `EXCLUDED_USER_IDS=123456789,987654321`）。

### 1.4 サービス URL の確認

デプロイ完了後に表示される URL（例: `https://onene-api-xxxx-an.a.run.app`）を控えておきます。
後述の VPS 側設定で `CLOUD_RUN_URL` に使用します。

### 1.5 動作確認

```bash
curl https://onene-api-xxxx-an.a.run.app/health
# {"status":"ok"} が返れば OK
```

---

## 2. BOT のデプロイ（XServer VPS）

### 2.1 VPS へ SSH 接続

```bash
ssh USERNAME@YOUR_VPS_IP
```

### 2.2 リポジトリのクローン

```bash
git clone https://github.com/YOUR_ORG/hayonero-agent.git
cd hayonero-agent
```

### 2.3 Python 環境のセットアップ

```bash
cd bot/
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 2.4 環境変数ファイルの作成

```bash
cat > .env << 'EOF'
DISCORD_TOKEN=your_discord_bot_token_here
CLOUD_RUN_URL=https://onene-api-xxxx-an.a.run.app
EOF
chmod 600 .env
```

### 2.5 動作確認（手動起動）

```bash
source .venv/bin/activate
export $(cat .env | xargs)
python main.py
```

ログに `Logged in as ... (ID: ...)` が表示されれば正常起動しています。
`Ctrl+C` で停止します。

### 2.6 systemd サービスとして登録（常駐化）

```bash
# サービスファイルを作成
sudo tee /etc/systemd/system/onene-bot.service << EOF
[Unit]
Description=おねんねしろBOT Discord Client
After=network.target

[Service]
User=$USER
WorkingDirectory=$HOME/hayonero-agent/bot
EnvironmentFile=$HOME/hayonero-agent/bot/.env
ExecStart=$HOME/hayonero-agent/bot/.venv/bin/python main.py
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
EOF

# サービスを有効化・起動
sudo systemctl daemon-reload
sudo systemctl enable onene-bot
sudo systemctl start onene-bot
```

### 2.7 サービス状態の確認

```bash
sudo systemctl status onene-bot
sudo journalctl -u onene-bot -f  # ログをリアルタイム確認
```

---

## 3. 更新手順

### API を更新する場合

```bash
cd api/
gcloud run deploy onene-api --source . --region asia-northeast1
```

### BOT を更新する場合

```bash
# VPS 上で
cd hayonero-agent/
git pull
sudo systemctl restart onene-bot
```

---

## 4. 環境変数リファレンス

| 変数名 | コンポーネント | 必須 | 説明 |
|--------|--------------|------|------|
| `DISCORD_TOKEN` | bot | ✓ | Discord BOT トークン |
| `CLOUD_RUN_URL` | bot | ✓ | Cloud Run サービスの URL |
| `CALM_DOWN_TIME_MIN` | api | | 返信後の沈黙時間（分）。デフォルト: `5` |
| `QUIET_HOUR_START` | api | | 監視開始時刻（JST、0〜23）。デフォルト: `0` |
| `QUIET_HOUR_END` | api | | 監視終了時刻（JST、1〜24、排他的）。デフォルト: `3` |
| `EXCLUDED_USER_IDS` | api | | 監視除外するユーザー ID（カンマ区切り）。デフォルト: `""` |
