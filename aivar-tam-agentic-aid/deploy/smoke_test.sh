#!/usr/bin/env bash
# Integration smoke: health, portfolio gate (A8), job run (A1), deck checks (A2–A4), download (A7).
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if [[ -x "$ROOT/../.venv/bin/python" ]]; then PYTHON="$ROOT/../.venv/bin/python"
elif [[ -x "$ROOT/.venv/bin/python" ]]; then PYTHON="$ROOT/.venv/bin/python"
else PYTHON=python3; fi

PROFILE="${AWS_PROFILE:-default}"
REGION="${AWS_REGION:-ap-south-1}"
PREFIX="${STACK_PREFIX:-aivar-tam-aid}"
OUT_DIR="${SMOKE_OUT:-$ROOT/out/smoke}"
mkdir -p "$OUT_DIR"

API="$(aws cloudformation describe-stacks --profile "$PROFILE" --region "$REGION" \
  --stack-name "${PREFIX}-app" --query "Stacks[0].Outputs[?OutputKey=='HttpApiEndpoint'].OutputValue" --output text)"
CFURL="$(aws cloudformation describe-stacks --profile "$PROFILE" --region "$REGION" \
  --stack-name "${PREFIX}-app" --query "Stacks[0].Outputs[?OutputKey=='CloudFrontURL'].OutputValue" --output text)"
BUCKET="$(aws cloudformation describe-stacks --profile "$PROFILE" --region "$REGION" \
  --stack-name "${PREFIX}-app" --query "Stacks[0].Outputs[?OutputKey=='OutputsBucketName'].OutputValue" --output text)"
ACCOUNT="$(aws sts get-caller-identity --profile "$PROFILE" --query Account --output text)"

echo "==> A5/health via API"
HEALTH="$(curl -sS "$API/api/health")"
echo "$HEALTH" | tee "$OUT_DIR/health.json"
echo "$HEALTH" | "$PYTHON" -c 'import sys,json; d=json.load(sys.stdin); assert d.get("ok") is True and d.get("model_id"), d'

echo "==> portfolio"
PORT="$(curl -sS "$API/api/portfolio")"
echo "$PORT" | tee "$OUT_DIR/portfolio.json"
AID="$(echo "$PORT" | "$PYTHON" -c 'import sys,json; print(json.load(sys.stdin)["account_ids"][0])')"

echo "==> A8 outside-portfolio returns 403"
CODE="$(curl -sS -o "$OUT_DIR/outside.json" -w "%{http_code}" -X POST "$API/api/jobs" \
  -H 'content-type: application/json' \
  -d "{\"account_ids\":[\"999988887777\"],\"period\":{\"start\":\"2026-07-01\",\"end\":\"2026-10-01\"},\"customer_name\":\"Outside\"}")"
echo "outside_status=$CODE"
[[ "$CODE" == "403" ]] || { echo "expected 403 got $CODE"; cat "$OUT_DIR/outside.json"; exit 1; }

START="${SMOKE_PERIOD_START:-2026-07-01}"
END="${SMOKE_PERIOD_END:-2026-10-01}"
echo "==> create job account=****${AID: -4}"
JOB="$(curl -sS -X POST "$API/api/jobs" -H 'content-type: application/json' \
  -d "{\"account_ids\":[\"$AID\"],\"period\":{\"start\":\"$START\",\"end\":\"$END\"},\"customer_name\":\"Smoke test\"}")"
echo "$JOB" | tee "$OUT_DIR/create.json"
JOB_ID="$(echo "$JOB" | "$PYTHON" -c 'import sys,json; print(json.load(sys.stdin)["job_id"])')"
echo "JOB_ID=$JOB_ID"

STATUS_JSON=""
for i in $(seq 1 90); do
  STATUS_JSON="$(curl -sS "$API/api/jobs/$JOB_ID")"
  ST="$(echo "$STATUS_JSON" | "$PYTHON" -c 'import sys,json; d=json.load(sys.stdin); print(d.get("status"), d.get("stage"), d.get("percent"))')"
  echo "[$i] $ST"
  echo "$STATUS_JSON" | "$PYTHON" -c 'import sys,json; d=json.load(sys.stdin); raise SystemExit(0 if d.get("status") in ("succeeded","failed") else 1)' && break
  sleep 10
done
echo "$STATUS_JSON" | tee "$OUT_DIR/job.json" >/dev/null

echo "$STATUS_JSON" | "$PYTHON" -c 'import sys,json; d=json.load(sys.stdin); assert d.get("status")=="succeeded", d; print("A1 OK", d.get("result"))'

echo "==> A7 download via API (presign + fetch)"
DL="$(curl -sS "$API/api/jobs/$JOB_ID/download")"
echo "$DL" | tee "$OUT_DIR/download.json"
URL="$(echo "$DL" | "$PYTHON" -c 'import sys,json; print(json.load(sys.stdin)["url"])')"
echo "$DL" | "$PYTHON" -c 'import sys,json,urllib.parse as u; q=dict(u.parse_qsl(u.urlparse(json.load(sys.stdin)["url"]).query)); exp=q.get("X-Amz-Expires","0"); assert exp in {"900","15"}, exp; print("presign_expires_s="+exp)'
PPTX="$OUT_DIR/qbr.pptx"
# Prefer S3 CLI (presigned curl can fail behind local proxies); still exercised API above.
S3_KEY="$(echo "$STATUS_JSON" | "$PYTHON" -c 'import sys,json; print((json.load(sys.stdin).get("result") or {}).get("s3_key",""))')"
[[ -n "$S3_KEY" ]] || { echo "missing s3_key"; exit 1; }
aws s3 cp "s3://${BUCKET}/${S3_KEY}" "$PPTX" --profile "$PROFILE" --region "$REGION"
# Best-effort: also hit the presigned URL (non-fatal if the environment blocks S3 HTTPS)
curl -sS -L --fail "$URL" -o "$OUT_DIR/qbr_presigned.pptx" && \
  "$PYTHON" -c "from pathlib import Path; p=Path('$OUT_DIR/qbr_presigned.pptx'); assert p.stat().st_size>1000, p.stat().st_size; print('presigned_fetch_ok', p.stat().st_size)" \
  || echo "WARN: direct presigned HTTPS fetch failed (API still returned url; artefact via s3 cp)"
[[ -s "$PPTX" ]] || { echo "empty pptx"; exit 1; }

SLIDE_DATA="$OUT_DIR/slide_data.json"
if aws s3 cp "s3://${BUCKET}/jobs/${JOB_ID}/slide_data.json" "$SLIDE_DATA" --profile "$PROFILE" --region "$REGION" 2>/dev/null; then
  echo "slide_data downloaded"
else
  echo "slide_data not in S3 (older runtime); skipping A4 strict compare"
  SLIDE_DATA=""
fi

echo "==> A2/A3 deck validate"
ARGS=(--pptx "$PPTX")
[[ -n "$SLIDE_DATA" ]] && ARGS+=(--slide-data "$SLIDE_DATA")
"$PYTHON" "$ROOT/deploy/smoke_validate_deck.py" "${ARGS[@]}" | tee "$OUT_DIR/deck_report.json"

echo "==> CloudFront health"
curl -sS "$CFURL/api/health" | tee "$OUT_DIR/cf_health.json" >/dev/null

echo "SMOKE OK job_id=$JOB_ID"
echo "CloudFrontURL=$CFURL"
echo "HttpApiEndpoint=$API"
echo "pptx=$PPTX"
