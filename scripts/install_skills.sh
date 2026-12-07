#!/usr/bin/env bash
set -euo pipefail

# 试玩评测指南四联 Agent Skills 一键安装脚本（macOS / Linux）
# 支持两种用法：
#   1) 远程一行安装（无需 git clone、无需 Node）：
#      curl -fsSL https://raw.githubusercontent.com/chaojijunquan/game-playtest-guide/main/scripts/install_skills.sh | bash
#   2) 已克隆仓库本地运行：
#      bash scripts/install_skills.sh
#   3) 离线单测可把目标目录作为位置参数，覆盖默认的 8 个全局目录：
#      bash scripts/install_skills.sh /tmp/skills-a /tmp/skills-b
# 注意：本文件必须保持 UTF-8 无 BOM + LF 换行。

REPO="${SKILL_REPO:-chaojijunquan/game-playtest-guide}"
REF="${SKILL_REF:-main}"
SKILLS=(game-playtest-brief game-playtest-run game-playtest-eval game-playtest-gate)

TARGETS=(
  "${HOME}/.claude/skills"
  "${HOME}/.codex/skills"
  "${HOME}/.agents/skills"
  "${HOME}/.gemini/config/skills"
  "${HOME}/.kimi-code/skills"
  "${HOME}/.kimi/skills"
  "${HOME}/.cursor/skills"
  "${HOME}/.grok/skills"
)

if [[ $# -gt 0 ]]; then
  TARGETS=("$@")
fi

SRC_ROOT=""
TMP_DIR=""

cleanup() {
  if [[ -n "${TMP_DIR}" && -d "${TMP_DIR}" ]]; then
    rm -rf "${TMP_DIR}"
  fi
}
trap cleanup EXIT

if [[ -n "${BASH_SOURCE[0]:-}" && -f "${BASH_SOURCE[0]}" ]]; then
  SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
  CANDIDATE="$(cd "${SCRIPT_DIR}/.." && pwd)/skills"
  if [[ -f "${CANDIDATE}/game-playtest-brief/SKILL.md" ]]; then
    SRC_ROOT="${CANDIDATE}"
    echo "[INFO] Local mode: ${SRC_ROOT}"
  fi
fi

if [[ -z "${SRC_ROOT}" ]]; then
  TMP_DIR="$(mktemp -d)"
  TAR_URL="https://github.com/${REPO}/archive/refs/heads/${REF}.tar.gz"
  echo "[INFO] Downloading ${TAR_URL} ..."
  curl -fsSL "${TAR_URL}" | tar -xz -C "${TMP_DIR}"
  EXTRACTED="$(find "${TMP_DIR}" -mindepth 1 -maxdepth 1 -type d | head -n 1)"
  if [[ -z "${EXTRACTED}" || ! -d "${EXTRACTED}/skills" ]]; then
    echo "[ERROR] skills/ directory not found in downloaded archive." >&2
    exit 1
  fi
  SRC_ROOT="${EXTRACTED}/skills"
fi

for target in "${TARGETS[@]}"; do
  mkdir -p "${target}"
  for skill in "${SKILLS[@]}"; do
    if [[ ! -f "${SRC_ROOT}/${skill}/SKILL.md" ]]; then
      echo "[ERROR] Missing SKILL.md in ${SRC_ROOT}/${skill}" >&2
      exit 1
    fi
    rm -rf "${target:?}/${skill}"
    cp -R "${SRC_ROOT}/${skill}" "${target}/${skill}"
  done
  echo "[OK] Installed ${#SKILLS[@]} skill(s) -> ${target}"
done

echo ""
echo "Done! Restart your CLI / IDE session to load game-playtest-brief / game-playtest-run / game-playtest-eval / game-playtest-gate."
