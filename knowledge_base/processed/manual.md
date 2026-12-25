# AI Coding 编程使用手册

大纲

1.环境与路径总览
1.1插件包路径
1.2配置文件路径
2.申请api key
3.vscode 配置 codex 扩展插件
3.1在windows系统下
3.2在Linux系统下
4.vscode 配置pi agent 扩展插件
4.1在windows系统下
4.2在Linux系统下
5.常见问题解决
6.etx服务器配置中文输入法

## ▌ 01 环境与路径总览

### 1. 插件包路径

按「网络环境 × 平台」查找预下载好的插件安装包.vsix文件。

| 环境 | Windows | Linux |
| --- | --- | --- |
| VDI 内网 | / | etx服务器：/tools/Others/Vscode1.126.0/plugin |
| 外网 | 企业微信 → 微盘 → 常用软件 | 企业微信 → 微盘 → 常用软件 |

### 2. 配置文件路径

配置文件auth.json、config.toml、models.json在不同系统和扩展中的配置路径。

| 环境 | Codex | Pi Agent |
| --- | --- | --- |
| Windows | C:\Users\<用户名>\.codex\ | C:\Users\<用户名>\.pi\agent\ |
| 软件Linux Docker | /root/<用户名>/.codex/ | /root/<用户名>/.pi/agent/ |
| 软件Linux 宿主机 | /home/<用户名>/.codex/ | /home/<用户名>/.pi/agent/ |
| 硬件Linux | /proj/<用户名>//.codex/ | /proj/<用户名>//.pi/agent/ |

## ▌ 02 申请api key

软件同学，使用外网访问 http://sw.tokens.transcputing.com:8081/ 申请

硬件同学，使用VDI内网访问 http://hw.tokens.transcputing.com:8081/ 申请

不限制邮箱，企业邮箱、qq、个人邮箱均可

## ▌ 03 vscode 配置 codex 扩展插件

### 3.1在windows系统下

首先安装codex扩展。不用在应用商店中安装OpenAI的codex扩展，而是使用从vsix安装。安装方式如下：

1. 下载安装包 硬件同学：在VDI内网，etx服务器上依次打开/tools/Others/Vscode1.126.0/plugin 选择openai-chatgpt-26.5810.52044-win-x64.vsix（注意此处是win版本的，不要选成了linux版本）。 软件同学：在企业微信-微盘-常用软件，下载openai.chatgpt-26.5810.52044@win32-x64.vsix（注意此处是win版本的，不要选成了linux版本）。 见图 img_001

2. 安装 vsix 插件 打开vscode，按照图片所示操作。点击从vsix上安装后，选择上一步的vsix文件。 见图 img_002 注：如遇到安装vsix报错联系身边已经安装codex的同事将解压文件夹放置在自己的xxx（你的用户名）\.vscode\extensions下。

3. 复制配置文件 硬件同学：在VDI内网，把X:\光羽内部共享\AI_Coding 里面的config.toml、auth.json、models.json三个文件copy到C:\Users\xxx（你的用户名）\.codex 目录下。 见图 img_003 软件同学：把企业微信-微盘-常用软件 里面的config.toml、auth.json、models.json三个文件copy到C:\Users\xxx（你的用户名）\.codex 目录下。 见图 img_004

4. 修改配置文件 修改auth.json文件，api-key填写为第一步申请的api key。 修改config.toml，修改图中的两处。 见图 img_005

5. 重启验证 配置后重启vscode 成功显示如下。 见图 img_006

![img_001](../images/img_001.png)

![img_002](../images/img_002.jpg)

![img_003](../images/img_003.png)

![img_004](../images/img_004.png)

![img_005](../images/img_005.png)

![img_006](../images/img_006.png)

### 3.2在Linux系统下

首先vscode远程连接服务器。

软件同学：直接在vscode ssh连接服务器。操作如下图所示。

![img_007](../images/img_007.png)

如果是ssh连接至远程服务器并接入docker容器内使用codex，要先通过vscode ssh连接至远程服务器，并连接到容器内；如果是接入服务器宿主机使用codex，通过vscode ssh连接至远程服务器即可。

硬件同学

在使用的etx服务器上依次输入以下命令，唤起vsocode。

```bash
module load Vscode1.126.0/1.126.0
code
```

配置codex扩展步骤如下：

1. 下载安装包 硬件同学：在VDI内网的etx服务器上，依次打开 /tools/Others/Vscode1.126.0/plugin 选中codex的linux版本安装包.vsix文件。 软件同学：在企业微信-微盘-常用软件 下载openai-chatgpt-26.5810.52044-linux-x64.vsix（linux版本） 然后将vsix插件上传至服务器个人目录或者本地目录。

2. 安装 vsix 插件 用vsix方式安装codex插件，操作如下图所示。 见图 img_008

3. 选择 vsix 文件 点击从vsix安装后，找到存放vsix文件的目录。如果vsix文件存放在本地目录，点击显示本地。点击上一步下载的vsix文件。 见图 img_009

4. 输入 API 密钥 等待插件安装完成，codex登录页面提示输入api密钥，然后输入申请得到的api-key 注：如遇到安装vsix报错联系身边已经安装codex的同事将解压文件夹放置在自己的xxx（你的用户名）\.vscode\extensions下。

5. 复制配置文件 硬件同学：VDI内网使用，把X:\光羽内部共享\AI_Coding 里面的config.toml、auth.json、models.json三个文件上传到/proj/xxx(你的用户名)/.codex 目录下 如果不会上传文件注意不要直接在etx上通过g models.json写入（可能是字符集会导致插件解析配置失败），而是vscode->open file 打开models.json文件（没有先创建空文件，找不到文件的，右键把隐藏文件选项勾选）在vscode中粘贴内容 ctrl+s保存 软件同学：把企业微信-微盘-常用软件 里面的config.toml、auth.json、models.json三个文件上传或者vim到/root/<用户名>/.codex/或者/home/<用户名>/.codex/ 目录下。 见图 img_010 见图 img_011

6. 修改配置文件 修改auth.json文件，api-key填写为第一步申请的api key。 修改config.toml，修改图中的两处。 见图 img_012

7. 重启验证 配置后重启vscode。

![img_008](../images/img_008.jpg)

![img_009](../images/img_009.png)

![img_010](../images/img_010.png)

![img_011](../images/img_011.png)

![img_012](../images/img_012.png)

## ▌ 04 vscode 配置pi agent 扩展插件

### 4.1在windows系统下

配置方式如下：

下载安装包
硬件同学：在VDI内网的etx服务器上，依次打开 /tools/Others/Vscode1.126.0/plugin 下载cdervis.vscode-pi-0.41.0-vscode1.97-node20.vsix
软件同学：在企业微信-微盘-常用软件 选中cdervis.vscode-pi-0.41.0.vsix下载
在vscode中安装pi agent扩展插件
操作如下图所示。选择上一步下载的vsix文件。
见图 img_013
创建models.json文件
在C:\Users\xxx（你的用户名）\.pi\agent"下创建models.json。
将以下内容粘贴到models.json文件中。修改"baseUrl" ，硬件用hw ，软件用sw。 "apiKey" 使用自己申请的。
重启vscode
改完后关闭所有vscode窗口，重启vscode 即可。
见图 img_014
内置工具记得打开
见图 img_015

```json
{
  "$schema": "https://pi.dev/schemas/models.schema.json",
  "providers": {
    "litellm": {
      "name": "LiteLLM",
      "baseUrl": "http://sw.tokens.transcputing.com",
      "api": "openai-completions",
      "apiKey": "xxxx",
      "headers": {},
      "compat": {
        "supportsReasoningEffort": true,
        "maxTokensField": "max_tokens",
        "sendSessionAffinityHeaders": true,
        "sessionAffinityFormat": "openrouter"
      },
      "models": [
        {
          "id": "glm-5.3",
          "name": "GLM-5.3",
          "reasoning": true,
          "thinkingLevelMap": {
            "off": null,
            "minimal": "low",
            "low": "low",
            "medium": "medium",
            "high": "high",
            "xhigh": "max",
            "max": "max"
          },
          "input": [
            "text"
          ],
          "contextWindow": 262144,
          "maxTokens": 16384,
          "inputLimits": {
            "maxRequestBytes": 52428800
          },
          "cost": {
            "input": 0,
            "output": 0,
            "cacheRead": 0,
            "cacheWrite": 0
          },
          "promptCache": {
            "short": 300,
            "long": 3600
          },
          "samplingParams": {
            "temperature": 0.9,
            "top_p": 0.95
          },
          "samplingParamsByThinkingLevel": {
            "off": {
              "temperature": 0.9
            },
            "high": {
              "top_k": 20
            }
          }
        },
        {
          "id": "deepseek",
          "name": "Deepseek Flash",
          "reasoning": true,
          "thinkingLevelMap": {
            "off": null,
            "minimal": "low",
            "low": "low",
            "medium": "medium",
            "high": "high",
            "xhigh": "max",
            "max": "max"
          },
          "input": [
            "text",
            "image"
          ],
          "contextWindow": 300000,
          "maxTokens": 32000,
          "cost": {
            "input": 0,
            "output": 0,
            "cacheRead": 0,
            "cacheWrite": 0
          },
          "samplingParams": {
            "temperature": 0.95,
            "top_p": 0.95
          }
        }
      ]
    }
  }
}
```

![img_013](../images/img_013.png)

![img_014](../images/img_014.png)

![img_015](../images/img_015.png)

### 4.2在Linux系统下

软件同学:通过vscode ssh远程连接服务器

硬件同学:需要在etx服务器依次输入以下命令唤起vscode

```bash
module load Vscode1.126.0/1.126.0
code
```

配置方式如下：

下载vsix文件
硬件同学：在VDI内网的etx服务器上，依次打开 /tools/Others/Vscode1.126.0/plugin 选中cdervis.vscode-pi-0.41.0-vscode1.97-node20.vsix
软件同学：在企业微信-微盘-常用软件 选中cdervis.vscode-pi-0.41.0.vsix
在vscode中安装pi agent扩展插件
操作如下图所示。选择上一步下载的vsix文件。
见图 img_016
创建models.json文件
硬件同学：在/proj/xxx（你的用户名）/.pi/agent 下创建models.json。
软件同学：在/home/xxx（你的用户名）/.pi/agent 下创建models.json。
models.json文件内容：同4.1节（在windows系统下）第三步的代码块内容。修改"baseUrl" ，硬件用hw ，软件用sw。 "apiKey" 使用自己申请的。
重启vscode
同上面4.1节在windows系统下的第四步

![img_016](../images/img_016.png)

## ▌ 05 常见问题解决

codex shell 命令不可用、tool_call 调用失败
本质是模型输出的工具调用命令、参数不符合agent调用规则导致被hardness拒绝，按照如下步骤操作：第一步在config.toml新增一行配置如下图
见图 img_017
第二步必须新开一个会话（可以copy session id给AI 让他读取旧会话对话历史记录）
codex shell 无法执行命令
具体报错类似：
见图 img_018
设置为full 权限
见图 img_019
模型的cot 思维链反复输出相同字符或者模型输出明显退化、工具调用失败
大部分是反复切换模型或者多次手动停止（但此时模型已经在输出思维链，思维链重复内容膨胀）。另外glm-5.3-flash模型智力不足，压缩的上下文可能诱导模型执行工具调用报错。总结下处理该类问题方法：1、不要同一个会话反复多次切换模型。2、不能因为等待时间过长就多次手动停止task
claude code 目前出现的问题较多，且问题很难追溯，建议切换到其他agent 使用 比如pi agent
codex 出现stream disconnected before completion: idle timeout waiting for SSE
见图 img_020
出现原因是当前机器请求过载，prefill时长超过codex 默认设置，解决方法是：1、查看当前机器流量情况，切换模型。2、config.toml增加一行配置如下图，修改后重启vscode
见图 img_021
codex出现
b'{"error":{"message":"Unsupported Responses APl input item type:
\'custom tool call\' None","type":"invalid request error","param":null,"code":400}}
见图 img_022
这是openai官方自定义的tool 使用模型不要让AI调这些工具，推理框架不支持。解决方法是在.codex/models.json中把 apply_patch_tool_type 这一行配置删除（新配置三处，旧配置两处）
然后必须新开会话 copy session id给AI 让他读取旧会话对话历史记录
如何copy codex session id
见图 img_023
服务器资源有限，需要限制使用，api-key限制并发8个请求同时running
见图 img_024
max_output_tokens 超过agent上限
思考强度越高，think越久，think的token也算在output token里面 超过最大输出长度限制后模型会主动终止输出。两个解决方法：1、调低思考强度。2、可能是任务难度过大。模型需要一直思考，可以主动拆解任务，降低难度
见图 img_025
软件服务器迁移到外网后，因为本地加密软件，会导致codex的配置文件修改后被加密 codex插件无法读取

![img_017](../images/img_017.png)

![img_018](../images/img_018.png)

![img_019](../images/img_019.png)

![img_020](../images/img_020.png)

![img_021](../images/img_021.png)

![img_022](../images/img_022.png)

![img_023](../images/img_023.png)

![img_024](../images/img_024.png)

![img_025](../images/img_025.png)

## ▌ 06 ETX服务器配置输入法

见 外网confluence ：http://10.12.10.132:8090/pages/viewpage.action?pageId=25950241
