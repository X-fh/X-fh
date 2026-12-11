#!/usr/bin/env bash
# LeKiwi 项目一键提交并推送到 GitHub 仓库
# 仓库：https://github.com/X-fh/X-fh.git
# 用法：
#   bash push_github.sh              # 自动生成提交说明（当前日期时间）
#   bash push_github.sh "提交说明"   # 自定义提交说明

set -euo pipefail

REPO_DIR="$HOME/Projects/lekiwi-ros2-humble"
REMOTE="origin"
BRANCH="main"

cd "$REPO_DIR"

# 提交说明：优先用命令行参数，否则用当前日期时间
if [ -n "${1:-}" ]; then
    MSG="$1"
else
    MSG="更新 $(date '+%Y-%m-%d %H:%M:%S')"
fi

echo "==> 检查远程仓库配置..."
if ! git remote get-url "$REMOTE" >/dev/null 2>&1; then
    echo "错误：未找到远程仓库 $REMOTE，请先配置。"
    exit 1
fi
git remote -v

echo "==> 拉取远程最新（防止冲突）..."
git pull --rebase "$REMOTE" "$BRANCH" || true

echo "==> 添加所有变更..."
git add -A

# 没有变更时直接退出
if git diff --cached --quiet; then
    echo "==> 没有需要提交的变更，仓库已是最新。"
    exit 0
fi

echo "==> 提交变更：$MSG"
git commit -m "$MSG"

echo "==> 推送到 $REMOTE/$BRANCH ..."
git push -u "$REMOTE" "$BRANCH"

echo ""
echo "✅ 已成功推送到 https://github.com/X-fh/X-fh.git"
git log --oneline -1
