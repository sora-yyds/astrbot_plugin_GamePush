import json
import os
import re
import random
import asyncio
from datetime import datetime, time as datetime_time, timedelta
from pathlib import Path
from astrbot.api.event import filter, AstrMessageEvent, MessageEventResult
from astrbot.api.star import Context, Star, register
from astrbot.api import logger, AstrBotConfig
import astrbot.api.message_components as Comp

@register("astrbot_plugin_GamePush", "--sora--", "游戏信息推送插件，识别游戏名称并推送游戏信息", "1.1.5")
class GamePushPlugin(Star):
    def __init__(self, context: Context, config: AstrBotConfig = None):
        super().__init__(context)
        self.config = config or {}
        self.games_data = {}
        # 按照 AstrBot 文档要求，持久化数据存储在 data/plugin_data/<插件名>/ 目录下
        self.plugin_data_dir = Path("data") / "plugin_data" / "astrbot_plugin_GamePush"
        self.games_file = self.plugin_data_dir / "games.json"
        self.daily_push_task = None  # 定时任务
        
    async def initialize(self):
        """加载游戏数据并启动定时任务"""
        try:
            # 确保插件数据目录存在
            self.plugin_data_dir.mkdir(parents=True, exist_ok=True)
            logger.info(f"插件数据目录: {self.plugin_data_dir}")
            
            if self.games_file.exists():
                with open(self.games_file, 'r', encoding='utf-8') as f:
                    self.games_data = json.load(f)
                logger.info(f"成功加载 {len(self.games_data)} 个游戏数据")
            else:
                # 创建默认游戏数据
                self.games_data = {
                    "原神": {
                        "name": "原神",
                        "description": "米哈游开发的开放世界冒险游戏",
                        "download_link": "https://ys.mihoyo.com/",
                        "tags": ["开放世界", "RPG", "免费"],
                        "aliases": ["原神", "genshin", "ys"]
                    },
                    "崩坏星穹铁道": {
                        "name": "崩坏：星穹铁道",
                        "description": "米哈游开发的回合制RPG游戏",
                        "download_link": "https://sr.mihoyo.com/",
                        "tags": ["回合制", "RPG", "免费"],
                        "aliases": ["星穹铁道", "星铁", "starrail", "sr"]
                    },
                    "绝区零": {
                        "name": "绝区零",
                        "description": "米哈游开发的都市幻想动作游戏",
                        "download_link": "https://zzz.mihoyo.com/",
                        "tags": ["动作", "都市", "免费"],
                        "aliases": ["绝区零", "zzz", "zenless"]
                    },
                    "黑神话悟空": {
                        "name": "黑神话：悟空",
                        "description": "游戏科学开发的西游题材动作RPG游戏",
                        "download_link": "https://www.heishenhua.com/",
                        "tags": ["动作", "RPG", "西游", "单机"],
                        "aliases": ["黑神话", "悟空", "black myth"]
                    }
                }
                # 保存默认游戏数据
                with open(self.games_file, 'w', encoding='utf-8') as f:
                    json.dump(self.games_data, f, ensure_ascii=False, indent=2)
                logger.info(f"创建默认游戏数据文件: {self.games_file}")
            
            # 启动定时推送任务
            if self.config.get('enable_daily_push', False):
                self.start_daily_push_task()
        except Exception as e:
            logger.error(f"加载游戏数据失败: {e}")

    # 推送目标管理命令
    @filter.command("添加游戏推送")
    async def add_push_target(self, event: AstrMessageEvent):
        """将当前会话加入定时推送目标

        建议在目标QQ群内执行本命令。
        """
        try:
            targets = self.config.get('push_targets', [])
            if not isinstance(targets, list):
                targets = []
            umo = event.unified_msg_origin
            if umo in targets:
                yield event.plain_result("已在游戏推送列表中。")
                return
            targets.append(umo)
            self.config['push_targets'] = targets
            if hasattr(self.config, 'save_config'):
                self.config.save_config()
            yield event.plain_result("✅ 已添加当前会话为定时游戏推送目标。")
        except Exception as e:
            logger.error(f"添加推送目标失败: {e}")
            yield event.plain_result("❌ 添加失败，请查看日志。")

    @filter.command("删除游戏推送")
    async def remove_push_target(self, event: AstrMessageEvent):
        """将当前会话从定时推送目标中移除"""
        try:
            targets = self.config.get('push_targets', [])
            if not isinstance(targets, list) or not targets:
                yield event.plain_result("当前没有任何推送目标。")
                return
            umo = event.unified_msg_origin
            if umo in targets:
                targets.remove(umo)
                self.config['push_targets'] = targets
                if hasattr(self.config, 'save_config'):
                    self.config.save_config()
                yield event.plain_result("✅ 已移除当前会话的定时游戏推送。")
            else:
                yield event.plain_result("当前会话不在游戏推送列表中。")
        except Exception as e:
            logger.error(f"删除推送目标失败: {e}")
            yield event.plain_result("❌ 删除失败，请查看日志。")

    @filter.command("游戏推送列表")
    async def list_push_targets(self, event: AstrMessageEvent):
        """查看当前已配置的定时推送目标数量和提示"""
        targets = self.config.get('push_targets', [])
        if not isinstance(targets, list):
            targets = []
        cnt = len(targets)
        msg = f"当前定时游戏推送目标共 {cnt} 个。\n"
        msg += "提示: 在目标群内发送 /添加游戏推送 可加入到定时推送。"
        yield event.plain_result(msg)
    
    def search_game(self, keyword: str):
        """搜索游戏信息
        
        Args:
            keyword: 搜索关键词
            
        Returns:
            游戏信息字典，如果未找到则返回None
        """
        keyword_lower = keyword.lower().strip()
        
        # 精确匹配游戏名称或别名
        for game_key, game_info in self.games_data.items():
            if keyword_lower == game_info['name'].lower():
                return game_info
            
            # 检查别名
            if 'aliases' in game_info:
                for alias in game_info['aliases']:
                    if keyword_lower == alias.lower():
                        return game_info
        
        # 模糊匹配
        for game_key, game_info in self.games_data.items():
            if keyword_lower in game_info['name'].lower():
                return game_info
            
            # 检查别名模糊匹配
            if 'aliases' in game_info:
                for alias in game_info['aliases']:
                    if keyword_lower in alias.lower():
                        return game_info
        
        return None
    
    def format_game_info(self, game_info: dict) -> str:
        """格式化游戏信息为文本
        
        Args:
            game_info: 游戏信息字典
            
        Returns:
            格式化后的文本
        """
        text = f"▌ {game_info['name']}\n"
        text += f"▌ 简介：{game_info['description']}\n"
        
        if 'tags' in game_info and game_info['tags']:
            text += f"▌ 标签：{' | '.join(game_info['tags'])}\n"

        text += f"▌ 下载链接：{game_info['download_link']}"
        
        return text

    @filter.command("查游戏")
    async def search_game_cmd(self, event: AstrMessageEvent, game_name: str):
        """查询游戏信息
        
        使用方法: /查游戏 游戏名称
        """
        game_info = self.search_game(game_name)
        
        if game_info:
            result_text = self.format_game_info(game_info)
            yield event.plain_result(result_text)
        else:
            yield event.plain_result(f"❌ 未找到游戏：{game_name}")
    
    @filter.command("游戏列表")
    async def list_games(self, event: AstrMessageEvent):
        """列出所有游戏"""
        if not self.games_data:
            yield event.plain_result("暂无游戏数据")
            return
        
        game_list = "▌ 游戏列表：\n"
        for idx, (key, game_info) in enumerate(self.games_data.items(), 1):
            game_list += f"{idx}. {game_info['name']}\n"
        
        yield event.plain_result(game_list)
    
    @filter.event_message_type(filter.EventMessageType.GROUP_MESSAGE)
    async def auto_detect_game(self, event: AstrMessageEvent):
        """自动检测并回复游戏信息（仅在群聊中）"""
        message = event.message_str.strip()
        
        # 跳过指令消息
        if message.startswith('/'):
            return
        
        # 正则匹配模式：检测是否包含游戏关键词
        # 例如：有人推荐原神吗、原神好玩吗、想玩星穹铁道等
        patterns = [
            r'(?:推荐|介绍|了解|想玩|下载|安装)\s*([^\s，。？！,.\?!]+)',
            r'([^\s，。？！,.\?!]+)\s*(?:好玩吗|怎么样|在哪下载|下载链接)',
            r'^([^\s，。？！,.\?!]+)$'  # 单独发送游戏名
        ]
        
        for pattern in patterns:
            match = re.search(pattern, message)
            if match:
                keyword = match.group(1)
                game_info = self.search_game(keyword)
                
                if game_info:
                    result_text = self.format_game_info(game_info)
                    yield event.plain_result(result_text)
                    event.stop_event()  # 停止事件传播
                    return

    def start_daily_push_task(self):
        """启动每日定时推送任务"""
        if self.daily_push_task and not self.daily_push_task.done():
            logger.info("定时推送任务已在运行")
            return
        
        self.daily_push_task = asyncio.create_task(self._daily_push_loop())
        logger.info("定时推送任务已启动")
    
    async def _daily_push_loop(self):
        """每日推送循环任务"""
        while True:
            try:
                # 获取配置的推送时间
                push_time_str = self.config.get('push_time', '09:00')
                hour, minute = map(int, push_time_str.split(':'))
                
                # 计算下次推送时间
                now = datetime.now()
                target_time = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
                
                # 如果今天的推送时间已过，则设置为明天
                if now >= target_time:
                    target_time = target_time + timedelta(days=1)
                
                # 计算等待时间
                wait_seconds = (target_time - now).total_seconds()
                logger.info(f"下次推送时间: {target_time.strftime('%Y-%m-%d %H:%M:%S')}, 等待 {wait_seconds/3600:.2f} 小时")
                
                # 等待到推送时间
                await asyncio.sleep(wait_seconds)
                
                # 执行推送
                await self._do_daily_push()
                
            except asyncio.CancelledError:
                logger.info("定时推送任务已取消")
                break
            except Exception as e:
                logger.error(f"定时推送任务出错: {e}")
                # 出错后等待1小时再重试
                await asyncio.sleep(3600)
    
    async def _do_daily_push(self):
        """执行每日推送"""
        try:
            if not self.games_data:
                logger.warning("游戏数据为空，无法推送")
                return
            
            # 优先使用会话ID列表（更可靠的主动推送方式）
            push_targets = self.config.get('push_targets', [])
            push_count = self.config.get('push_game_count', 2)

            # 无推送目标则提示用户添加
            if (not isinstance(push_targets, list)) or (not push_targets):
                logger.warning("未配置推送目标。请在目标群内发送 /添加游戏推送 完成绑定。")
                return
            
            # 随机选择游戏
            games_list = list(self.games_data.values())
            selected_games = random.sample(games_list, min(push_count, len(games_list)))
            
            # 构建推送消息
            message = "▌每日游戏推荐\n"
            for idx, game in enumerate(selected_games, 1):
                message += f"【推荐 {idx}】\n"
                message += self.format_game_info(game)
                if idx < len(selected_games):
                    message += "\n" + "="*30 + "\n"
            
            # 追加游戏许愿表单链接（可配，仅在整条消息末尾追加一次）
            wish_url = (self.config.get('wish_form_url') or '').strip()
            if wish_url:
                message += f"\n\n提交你想添加的游戏：{wish_url}"

            # 向每个推送目标发送
            for session in push_targets:
                try:
                    # 使用 MessageChain 发送消息
                    from astrbot.api.event import MessageChain
                    message_chain = MessageChain().message(message)

                    await self.context.send_message(session, message_chain)
                    logger.info(f"成功向 {session} 推送游戏信息")

                    # 避免发送过快
                    await asyncio.sleep(1)
                except Exception as e:
                    logger.error(f"向 {session} 推送失败: {e}")
                    import traceback
                    logger.error(traceback.format_exc())
            
            logger.info("每日推送完成")
        except Exception as e:
            logger.error(f"执行每日推送时出错: {e}")

    @filter.command("测试推送")
    async def test_push(self, event: AstrMessageEvent):
        """测试推送功能（仅限群聊）"""
        if not event.get_group_id():
            yield event.plain_result("此指令仅在群聊中可用")
            return
        
        if not self.games_data:
            yield event.plain_result("游戏数据为空，无法推送")
            return
        
        # 随机选择游戏
        push_count = self.config.get('push_game_count', 2)
        games_list = list(self.games_data.values())
        selected_games = random.sample(games_list, min(push_count, len(games_list)))
        
        # 构建消息
        message = "每日游戏推荐（测试）\n"
        for idx, game in enumerate(selected_games, 1):
            message += f"【推荐 {idx}】\n"
            message += self.format_game_info(game)
            if idx < len(selected_games):
                message += "\n" + "="*30 + "\n"
        
        # 追加游戏许愿表单链接（可配，仅在整条消息末尾追加一次）
        wish_url = (self.config.get('wish_form_url') or '').strip()
        if wish_url:
            message += f"\n\n提交你想添加的游戏：{wish_url}"
        
        yield event.plain_result(message)

    async def terminate(self):
        """插件卸载时的清理工作"""
        # 取消定时任务
        if self.daily_push_task and not self.daily_push_task.done():
            self.daily_push_task.cancel()
            try:
                await self.daily_push_task
            except asyncio.CancelledError:
                pass
            logger.info("定时推送任务已停止")
        
        logger.info("GamePush插件已卸载")
