# 懒兔子中医学堂

本工程由两个可独立启动的服务组成。游戏接口使用 1818 端口，运营工作台默认使用 1819 端口。两个服务共享同一 MySQL 数据库、初始化器及规则模型。H5 通过 Fetch 读写服务端，可以独立托管，也可直接打开本地 HTML。

## AI 问答与陈皮商品卡

知识问答默认按「是什么 → 古方依据（有核对过的资料时）→ 功效 → 适用人群 → 适用场景」呈现。陈皮的古方依据采用《太平惠民和剂局方》平胃散的配伍记载。[来源](https://zyj.beijing.gov.cn/sy/xsyd/201912/t20191219_1307085.html)

匹配陈皮科普或购买追问时，后端可附独立的店铺商品卡。个人症状、用药、特殊人群咨询隐藏商品卡。工作台「AI 商品推荐」可编辑陈皮名称、启停、微信口令与官方 HTTPS 商品链接。随版本预置提供的陈皮口令。只配口令时提供复制，用户在微信聊天中粘贴打开。填入支持域名的官方 HTTPS 商品地址后显示「查看商品」，仍需在微信店铺容器内确认跳转。

此更新新增 `lrz_aiproducts` 配置表，从新版发布目录依次运行已有工作台与游戏部署脚本即可。默认保留已配置的店铺和 DeepSeek 密钥。

## 本次更新

- 工作台「首页卡片」可独立替换两张入口背景，或恢复默认。入口建议 1240 × 800，轮播建议 1400 × 500，图片为 JPG、PNG 或 WebP，单张 5 MB 以内。手机首页轮播支持左右滑动，底部用三个小点提示切换（仅两张时显示两个点）。工作台「首页轮播」可设置每张的停留时间，范围 2–60 秒，默认 6 秒。
- 首页右下角「问AI」支持简短多轮对话。对话保留在当前页面会话里，点击「新对话」或切换账号即可清除。使用 DeepSeek 在线服务，仅发送对话文字，不附带玩家账号、题库、积分或会员资料。
- 工作台「题库」可下载 XLSX 模板、导出全库、导入。模板自带一条会被自动跳过的示例，绿色表头为必填字段。新增题目请从第 3 行开始，编号和版本留空。编辑已导出的题目时保留编号和版本。整批校验，出错可根据行号修改后重试。导入不删除未列出的老题，单次最多 5000 行。
- 「等级阶梯」按累计有效答题数计算，含练习及正式挑战，已经提交的题目计一次。等级阶梯默认 7 级，工作台可发布 2 至 30 级。既有玩家从历史答题数取得等级，调整阶梯后即时按新门槛显示。闯关解锁和有赞奖励继续使用首通记录。

### 现有服务器升级

从新版源码目录运行以下命令。升级会增加首页卡片和等级两张表，既有题库、会员、历史和积分继续使用原数据。工作台先升级以保证后台数据接口先就绪。第二条命令提示输入新的 DeepSeek 密钥并写入受保护的服务端配置。

```bash
sudo bash workbench/deploy.sh
sudo env LAZY_SETUP_DEEPSEEK=1 bash game/deploy.sh
```

服务器已配置 DeepSeek 时，按普通方式执行 `sudo bash game/deploy.sh` 即可保留密钥。原本使用外部反代的部署保留 `LAZY_EXTERNAL_PROXY=1` 参数。DeepSeek API 文档见 [对话接口](https://api-docs.deepseek.com/api/create-chat-completion/)。

## 工程入口

| 目录 | 内容与入口 |
| --- | --- |
| workbench/ | 工作台单体，Flask 在同一进程提供管理页面及管理接口。部署入口为 workbench/deploy.sh。 |
| game/frontend/ | 纯静态移动 H5。入口为 index.html，接口地址在 config.js 设置。 |
| game/backend/ | 游戏接口与独立后台任务。部署入口为 game/deploy.sh。 |
| common/ | 两个工程共用的 MySQL 模型、身份校验、事务与积分发送适配器。 |
| deployment/ | 两个部署入口调用的 Linux 环境安装、配置和 HTTPS 脚本。 |
| tests/ | 真实 MySQL、HTTP 及 Chromium 浏览器验收程序。 |

## 部署到服务器

从完整的 lazzyRabbitCode 目录执行。以同一台服务器、Ubuntu 22.04/24.04 或使用 dnf 的 CentOS Stream 9、systemd 为部署目标。安装阶段需要 root、系统软件仓库、Python 包源，以及到 MySQL 的网络连接。DNS 先将 lazy-rabbit.online 指向服务器。自管域名入口时，云安全组和防火墙放行 80、443，供 HTTPS 与证书校验使用。

```bash
sudo bash workbench/deploy.sh
sudo bash game/deploy.sh
```

每条命令独立完成对应工程部署。首次部署读取本机私有配置，或按模板提示输入 MySQL 密码。安装器复制程序到独立 release、创建 Python 环境、初始化数据库、检测端口、注册并启动 systemd、检查 HTTP 健康接口，再配置 Nginx。已有非本项目进程占用端口时会报告具体端口并退出。重复部署沿用现有配置和业务数据，基础题目只在首次初始化时导入。

| 地址或文件 | 用法 |
| --- | --- |
| https://lazy-rabbit.online/ | 玩家 H5，同时可作为有赞的网页入口。 |
| https://lazy-rabbit.online/api/health | 公网游戏健康检查，经 HTTPS 反代至 1818。 |
| https://lazy-rabbit.online/console/ | 工作台页面，经反代至本机 1819。 |
| /etc/lazy-rabbit/config.json | 服务器配置，root 可写，服务组可读。 |
| /etc/lazy-rabbit/initial-admin-password | 首次管理员 admin 的随机密码，仅 root 可读。 |

首次申请证书时 Certbot 会提示输入联系方式及确认条款。已有域名证书可用 LAZY_CERT_FILE 和 LAZY_CERT_KEY 指定证书链和私钥的绝对路径。若域名已有其他业务的反代，使用下列命令并在现有站点增加路由。

```bash
sudo env LAZY_EXTERNAL_PROXY=1 bash workbench/deploy.sh
sudo env LAZY_EXTERNAL_PROXY=1 bash game/deploy.sh
```

现有反代将 /api/ 保留路径转发至 127.0.0.1:1818，将 /console/ 去掉前缀后转发至 127.0.0.1:1819，将 / 指向 /var/www/lazy-rabbit。转发 Host，单请求体上限至少 7 MB。若管理端使用独立 HTTPS 域名，将该完整源写入 admin_origin。游戏 H5 的真实页面源写入 allowed_origins。默认配置含字符串 null，以支持直接双击本地 H5，通过 Bearer 凭证访问游戏接口。

## 数据库与配置

数据库目标为 111.231.81.40:8008，库名 ltz_db。公开模板 config.example.json 保留连接结构与指定目标。密码放在私有配置中。本机完整工作目录提供 .private/config.json。可分享的源码包排除了私有目录；部署该包时首次输入数据库密码即可。也可以预先在服务器提供受保护配置，再执行：

```bash
sudo env LAZY_CONFIG_SOURCE=/root/lazy-rabbit-shop.json bash game/deploy.sh
```

LAZY_CONFIG_SOURCE 用于首次生成服务器配置。后续修改 /etc/lazy-rabbit/config.json 后重启相应服务。mysql.tls_ca 支持 PEM 格式的 CA 路径，启用后验证证书和主机名。正式表前缀默认为 lrz_。初始化使用 MySQL 命名锁，两个工程同时首次部署也只初始化一套基础数据。生产初始化需要建表权限，运行期需要读写业务表。应用启动前可单独执行：

```bash
cd /opt/lazy-rabbit/game/current
sudo env LAZY_CONFIG=/etc/lazy-rabbit/config.json .venv/bin/python -m common.init
```

## 账号和权限

玩家首次进入可匿名学习与练习。运营可在工作台创建学员、设置初始密码、登记已核验的会员身份和有赞账户标识。玩家在“我的 → 切换账号”登录该学员。访客与登录账号分别保存进度，切换前的访客成绩归属原访客。正式闯关需要会员身份。

工作台管理员可管理全部模块。editor 负责题库、轮播和规则；support 可查学员与记录；finance 负责积分核对；viewer 为只读。服务器管理员使用下列命令创建员工或重设密码，旧员工会话随之撤销：

```bash
cd /opt/lazy-rabbit/workbench/current
sudo env LAZY_CONFIG=/etc/lazy-rabbit/config.json .venv/bin/python -m common.staff second-finance finance
```

有赞宿主自动登录采用可信**商家服务端**签发的一次性票据。将 login_url 配为商家授权入口，并在两端配置至少 32 字节的 login_bridge_secret 和同一 shop_id。商家授权入口需先验证店铺账号、买家身份与会员资格。它在服务端将 JSON 声明编码为无填充 Base64URL，再对这段编码文本用 HMAC-SHA256 签名，拼为“编码文本.十六进制签名”。声明字段为 shop、account、name、member、nonce 和 exp。exp 是未来两分钟内的毫秒时间戳，nonce 每次唯一。返回 H5 的 #ticket=… 片段，H5 随即清除片段并调用 /api/exchange。由有赞实际开放的宿主身份取得方式决定授权入口的实现；此仓库提供接收、验签和防重放端，以及可独立使用的学员账号登录。

## 积分对接与对账

会员首次按时达标时，通关记录、升级和奖励任务在同一事务落库。相同学员、关卡和奖励号分别受唯一约束。后台进程调用有赞自用型应用令牌接口及 youzan.crm.customer.points.increase 4.0.0；biz_value 固定使用本局的奖励号。业务回执确认成功后才更新已到账积分，个人中心保留逐笔状态时间线。显示金额只统计本游戏确认入账的奖励。积分不修改有赞会员等级。

默认 youzan.enabled 为 false，应得奖励保存在待转入队列。接入真实店铺时，填入 shop_id、client_id、client_secret 和与已验证买家标识对应的 account_type，在测试店确认接口权限、业务回执及原业务号行为后再开启发送。首次开启前核对已有待发奖励。已配置发送后，若会员绑定不符会标记受阻。发送超时、响应丢失、发出后进程崩溃会标记“待核对”，避免重复发送。运营在有赞后台按原业务号、店铺、买家和金额取得证据，由两名不同的财务或管理员先登记、后复核。确认同一笔到账才入余额；需要重发时必须先证实未受理。提议可以撤回重录。官方接口的真实店铺授权及真实资金类业务回执需要商家联调。

参考 [有赞自用型应用授权](https://doc.youzanyun.com/resource/doc/3031) 和 [有赞积分增加接口](https://doc.youzanyun.com/detail/API/0/872)。

## 玩法、接口与运维

- 学习组保存抽取快照与当前卡面。三档熟悉度安排 1、3、7 天后复习。浏览收藏与闯关分开统计。
- 每局冻结规则、题目与选项顺序。以数据库时间判定，达到截止时刻即超时。北京时间自然日按开局日扣次数。错题进入错题本，抵消只提高达标题数，始终保留真实准确率。
- 游戏 API 包含 /api/public、/api/me、/api/library、/api/study、/api/favorites、/api/rounds、/api/history、/api/wrong、/api/rewards。当前题提交前只返回题面和选项。写请求使用服务端身份、题位、事务锁和 Idempotency-Key。
- 管理 API 包含 /api/dashboard、/api/users、/api/questions、/api/banners、/api/config、/api/rounds、/api/rewards 和 /api/audit。管理和玩家令牌分域。题量不足时拒绝发布；已开局和历史记录独立保存快照。
- 每个 HTTP 写操作应使用一个新 UUID，网络结果不明时复用该 UUID 和原始载荷。事务保留常规请求的结果 30 天，首通、奖励和道具发放另有业务唯一约束。
- 服务状态可使用 systemctl status lazy-rabbit-workbench lazy-rabbit-game lazy-rabbit-points；日志可使用 journalctl -u lazy-rabbit-game -n 100。游戏端本地探活为 curl -fsS http://127.0.0.1:1818/api/health。健康检查会访问 MySQL。
- 做数据库备份时包含所有 lrz_ 表。回滚程序时保留与当前表结构兼容的上一 release。资料库外跳 ima 仍属于此前的可行性调研，本工程的业务链路独立于 ima。

## 再次运行验收

从工程根目录，在已安装 requirements.txt 的 Python 环境运行。复验使用 lrz_test_ 加随机串作为专用表前缀，完成后只清理本轮生成的表。测试配置强制关闭真实积分发送；积分接口回执由测试程序在自身进程中模拟。运行测试的 MySQL 账号需有创建、清理这些临时表的权限。

```bash
python -m pip install -r requirements.txt
python tests/verify.py --config /etc/lazy-rabbit/config.json
```

加入浏览器验收需 Node.js、Playwright 和 Chromium。安装 Node 测试依赖后运行 npx playwright install chromium，再执行 python tests/verify.py --config /etc/lazy-rabbit/config.json --browser。Playwright 模块不在当前目录时，可设置 PLAYWRIGHT_MODULE 为其绝对路径，CHROMIUM_PATH 可指定已有浏览器可执行文件。生产运行无需 Node.js。
