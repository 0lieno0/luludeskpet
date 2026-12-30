# Lulu 桌宠 · 协作约束（项目经理版）

## 一、范围（不做无关的事）
1. 默认只改 lulu_pet/、tests/、scripts/ 三个目录；assets/（185 个文件，约 70MB）和 *.spec 未经我明确同意不得改动。
2. 禁止读取、搜索或列出：.venv/、build_v*/、dist_v*/、build_updater/、dist_updater/、*.png/*.gif/*.exe 等二进制文件。只有我点名要看时才读。
3. README.md（27KB）只读与任务相关的小节，不准整篇读入。
4. 以本次任务为主，不扩大改动范围。之前已和我敲定的优化/重构可以顺带进行，但须在方案里单独列出；没说好的重构、改名、清理一律不做。

## 二、省钱（token / 算力 / 时间）
1. 动手前先给方案：要改哪几个文件、各改什么、顺带做的优化单独列出，不超过 8 行；我确认后再写代码。
2. 不生成任何总结文档、进度文件、报告、README 更新，除非我明确要。
3. 不调用图片生成 / 视频生成 / 素材脚本；需要新素材时先复用 assets/ 现有图，并给出文件名。
4. 回复结论先行：不贴大段已有代码、不贴完整 diff；改动只报「文件:行号 + 改了什么」。
5. 不擅自安装新依赖。确需新依赖时必须先问我，说明用途和替代方案，得到同意后再装。

## 三、提速
1. 解释器固定用 .venv\Scripts\python.exe，不要重复 pip install。
2. 跑测试先只跑相关模块：set QT_QPA_PLATFORM=offscreen 后 python -m unittest tests.test_xxx；提交前才跑全量 python -m unittest discover -s tests。
3. 不打包、不发版，除非我说「发版」。发版只走一条命令：python scripts/release.py --version 1.xx，不要手工跑 pyinstaller。
4. 所有改动先在本地进行并 commit 累积，不自动 push；我确认后把本地积累的提交统一 push 一次。lulu 分支每次 push 都会触发 windows-latest CI，攒批同时省 CI 次数。
5. 查代码用 Grep/Glob 定位到文件再读，不要从上到下通读 40~60KB 的 pet_window.py / character_gallery.py。

## 四、红线（错了会返工）
1. 在 lulu 分支上工作；新功能开 feat/xxx；不 force push、不改写历史。
2. 版本号三处必须一致：VERSION、lulu_pet/__init__.py、pyproject.toml，由 release.py 统一改，不手改。
3. 不提交 config/settings.json、config/lan.json、config/*_records.json、config/character_favorites.json（.gitignore 已覆盖，别加 -f）。
4. 未经我明确确认，禁止 git push；所有改动只留在本地 commit，等我确认后统一推送一次。push 失败时带参数重试：git -c http.curloptResolve="github.com:443:20.27.177.113" push。
5. push 之后必须等 CI 结束并把最终结果回报给我，不能只说「已推送」。
6. 禁止用「应该可以」「测试通过」当结论；必须贴实际执行的命令和输出末尾几行。
7. 不确定的文件名 / API / 字段先问我或先 Grep 确认，禁止臆造。