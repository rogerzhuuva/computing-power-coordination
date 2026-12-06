#!/bin/sh
# 把技能包装进一个技能目录（给不用 Claude Code 插件的环境）。
#   sh scripts/install-skills.sh            # 装到 ~/.claude/skills
#   sh scripts/install-skills.sh <目标目录>
# 每个技能装成 <目标目录>/cpc-<名字>；已有同名目录会被替换。
set -eu
here=$(cd "$(dirname "$0")/.." && pwd)
dest=${1:-"$HOME/.claude/skills"}
mkdir -p "$dest"
for d in "$here"/plugin/skills/*/; do
  name=cpc-$(basename "$d")
  rm -rf "${dest:?}/$name"
  cp -R "$d" "$dest/$name"
  echo "已安装 $dest/$name"
done
