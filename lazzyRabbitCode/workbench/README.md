# 运营工作台

app.py 在同一 Flask 进程内提供管理 API 和 static 中的页面。工作台登录后可编辑上架题目、发布规则、上传排序轮播、查看真实统计、发放道具、查询成绩和核对积分。

从完整工程根目录执行 sudo bash workbench/deploy.sh。默认公网入口为 https://lazy-rabbit.online/console/，工作台内部监听本机 1819。部署生成初始管理员密码。员工分权、双人积分复核和账号维护命令见根 README.md。
