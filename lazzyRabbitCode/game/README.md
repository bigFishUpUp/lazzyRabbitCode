# 互动游戏

frontend/index.html 为玩家入口。静态页面可放入有赞自研 H5 容器，或在浏览器直接打开；config.js 指向已部署的 HTTPS API。首次访问会建立独立访客档案。页面支持翻卡与收藏、限时闯关、道具抵消、错题重练、个人中心和积分明细。

backend/app.py 提供公开配置、学习和个人数据接口；backend/rounds.py 负责抽题、服务器计时、锁定答案和事务结算；backend/worker.py 负责超时局与积分任务。由根目录的 serve.py game 启动。完整目录内运行 sudo bash game/deploy.sh，服务监听 1818。复验、店铺登录、HTTPS 与积分配置见根 README.md。
