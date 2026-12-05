# 操作手册

给仓库所有者用。命令都在仓库根目录运行。日常加记录的步骤见 README 的"加一条记录"。

## 一、开启 Pages 和设置分支规则

这三件事只有仓库管理员本人能做，AI 代理做不了。

1. **开启 Pages**：仓库 Settings → Pages → Build and deployment → Source 选 **GitHub Actions**。
2. **保护 main**：Settings → Rules → Rulesets → New branch ruleset。Target branches 选 **Include default branch**（只保护 main；选成 All branches 会让所有分支都不能直接推送）。勾选：
   - Restrict deletions
   - Block force pushes（近期变化页靠提交历史生成，强推会把它抹掉）
   - Require a pull request before merging（审批人数 0）
3. **检查通过才能合并**：同一个规则集里勾 Require status checks to pass，添加检查 `build`。之后合并请求要等自动流程跑完变绿才能合并。

## 二、打标签发版

版本号用 `v` 加数字，例如 `v0.1.0`。标签必须打在 main 上的提交。

    git checkout main && git pull
    git tag v0.1.0
    git push origin v0.1.0

推送标签后，`release` 工作流重跑校验、生成带版本号的 PDF 并检查字体和文本层，然后建一个 Release 把 PDF 附上。在仓库的 Releases 页面下载。

不发版只想看 PDF：Actions → release → Run workflow，标签留空。PDF 在这次运行的 Artifacts 里。每次合并到 main 也会生成一份不带版本号的 PDF，在 `https://rogerzhuuva.github.io/computing-power-coordination/snapshot/report.pdf`。

## 三、更正一条记录

已发布的值有错时，直接改记录文件，同时填更正说明。例如把 `value` 从 1960 改成 2000：

    value: "2000"
    corrections:
      - date: "2026-12-10"
        field: value
        old_value: "1960"
        reason: 原文是 2000，录入时看错

- `field` 写被改的字段名。嵌套字段用点号（`scale.racks`）；列表里的一项用方括号，写该项的 `key` 或下标（政策条文写 `provisions[p1].quote`）。
- `old_value` 照改之前的值原样写。构建时会到提交历史里核对，历史里没出现过这个值就失败（报错 H002）。
- 更正后如果重新对照了原文，由你本人更新 `verification.verified_on`，提交说明末尾加一行 `Verified-by: 你的名字`。

提交、开合并请求、合并。上线后记录页显示新值，近期变化页出现一条"更正"。

要删除一条记录，不要删文件，也不要改文件名（编号一经使用不再变），在记录里加：

    tombstone:
      deleted_on: "2026-12-10"
      reason: 与 pol-xxx 重复

其他记录还引用着它时校验会失败，先把那些引用改掉。

## 四、发布了错误内容怎么撤回

**内容错了（某条记录录错）**：按第三节更正或删除。这是首选，历史上留有痕迹。

**整站坏了（页面打不开、大量记录消失）**：回到上一个好的版本。

1. 在 GitHub 的 Pull requests 里找到出问题的那个合并请求，点页面底部的 **Revert**，它会生成一个反向的合并请求。
2. 合并这个反向请求，自动流程会重新部署。
3. 不要对 main 强制推送，也不要用 `git reset` 改写 main。

**存了不该公开的文件**（例如误把有版权的报告全文放进 `archive/`）：先用一个新的提交删掉文件并把来源记录改成 `link-only`。文件仍留在提交历史里；如果必须从历史里清除，需要改写历史，这会破坏近期变化页，先停下来想清楚再做。

**空站防护拦住了部署**（报错 G001）：自动流程发现某类记录从有变无，或记录总数比线上少了两成以上。

- 不是有意的：多半是 `config.yaml` 的 `paths.data` 写错，或误删了文件。改回来再推送。
- 是有意的：在这次合并请求最后一个提交的说明末尾加一行 `Allow-Record-Drop: yes`，再推送。

**部署后检查失败**（工作流最后一步变红，提示线上没有出现本次提交号）：站点其实已经部署。等几分钟后打开网站看页脚的提交号；仍是旧的，就在 Actions 里对这次运行点 Re-run failed jobs。

## 五、发版失败怎么重跑

`release` 工作流失败时标签已经存在。**不要删标签重打**。

1. 打开失败的运行，看红色标注写的原因。常见的是 PDF 检查没过（报错 P001：字体没内嵌、文本层有部首码位、取不出指定词句）或校验失败。
2. 校验失败说明标签打在了一个不该发版的提交上：修好后在 main 上打一个新的版本号（例如 `v0.1.1`），旧标签留着不管。
3. PDF 的问题修好并合并到 main 后，同样打新版本号。
4. 只是临时故障（装字体超时等）：Actions → release → Run workflow，在输入框填原来的标签名，对同一个标签重跑。上传步骤可以重复执行，会覆盖同名文件。
