---
name: bw-workpack
description: 根据验收目标创建 Boundwright工作包并指定有含义的英文标识。用户说「帮我创建一个工作包」「建个工作包」或直接调用 $bw-workpack／/bw-workpack 时使用。Use when the user asks to create a Boundwright workpack ("create a workpack", "start a workpack") or invokes $bw-workpack / /bw-workpack directly; forwards to the canonical workpack creation procedure with a meaningful English identifier.
---

> 中文 | [English](SKILL.en.md)
>
> **语言 / Language**：显式语言要求优先；否则跟随用户当前消息语言。For English, read and follow [SKILL.en.md](SKILL.en.md) instead of the Chinese body below. Load only one language version; if an English version is unavailable, fall back to this Chinese file.

# 创建Boundwright工作包

在仓库原生插件中，先读取[工作包创建规程](../../assets/bw-workpack/SKILL.md)，再按规程在目标项目中创建工作包。宿主缺少 `bw` 命令时，使用可用的包安装入口。若正在Boundwright源码仓库工作，可使用 `python3 -m boundwright`。
