@echo off
chcp 65001 >nul
title Auto SaaS Agent - 自动赚钱机器人
cd /d %~dp0

echo ============================================================
echo   Auto SaaS Agent - 自动发现需求 + 生成产品 + 自动上线
echo   目标: Agent 自己找需求、自己开发、自己部署、自动进化
echo ============================================================
echo.

:loop
echo [%date% %time%] 开始新一轮循环...
python run.py
echo.
echo [%date% %time%] 本轮结束，休眠 30 分钟后继续...
echo.
timeout /t 1800 /nobreak >nul
goto loop
