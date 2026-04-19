#!/usr/bin/env python3
"""
命令行速查表生成工具
解析Shell历史记录，统计高频命令，生成Markdown或HTML格式的速查表
"""

import argparse
import collections
import os
import re
import json
import sys
import warnings
from datetime import datetime
from typing import Dict, List, Optional, Tuple, Any
from dataclasses import dataclass, field
from enum import Enum


DEFAULT_IGNORE_COMMANDS = ['cd', 'ls', 'pwd', 'echo', 'exit', 'clear', 'history', 'dirs']


class PathReplaceLevel(Enum):
    """路径替换粒度级别"""
    FULL = 'full'
    KEEP_BASENAME = 'basename'
    KEEP_LAST_TWO = 'last_two'
    NONE = 'none'


@dataclass
class CommandEntry:
    """单条命令记录的数据结构"""
    command: str
    args: List[str]
    full_command: str
    directory: Optional[str] = None
    timestamp: Optional[datetime] = None


@dataclass
class CommandStats:
    """命令统计结果的数据结构"""
    command: str
    count: int = 0
    arg_combos: Dict[str, int] = field(default_factory=lambda: collections.defaultdict(int))
    directories: Dict[str, int] = field(default_factory=lambda: collections.defaultdict(int))


@dataclass
class DirectoryStats:
    """目录上下文统计结果"""
    directory: str
    commands: Dict[str, int] = field(default_factory=dict)


@dataclass
class RawCommand:
    """原始命令数据，用于排序"""
    timestamp: int
    raw_content: str
    start_pos: int = 0
    end_pos: int = 0


class HistoryParser:
    """Shell历史记录解析器"""
    
    def __init__(self):
        pass
    
    def parse(self, content: str, shell_type: str) -> List[CommandEntry]:
        """根据Shell类型解析历史记录"""
        if shell_type == 'bash':
            return self._parse_bash(content)
        elif shell_type == 'zsh':
            return self._parse_zsh(content)
        elif shell_type == 'fish':
            return self._parse_fish(content)
        else:
            raise ValueError(f"不支持的Shell类型: {shell_type}")
    
    def _parse_bash(self, content: str) -> List[CommandEntry]:
        """
        解析Bash历史记录格式
        支持带时间戳（# 1234567890）和不带时间戳的格式
        按时间戳值排序（处理乱序）
        保留命令原始格式
        """
        timestamp_pattern = re.compile(r'^#\s*(\d+)\s*$', re.MULTILINE)
        
        has_timestamps = timestamp_pattern.search(content) is not None
        
        if has_timestamps:
            raw_commands = self._extract_timed_commands(content, timestamp_pattern)
            raw_commands.sort(key=lambda x: x.timestamp)
            return self._commands_from_raw(raw_commands)
        else:
            return self._parse_simple_lines(content)
    
    def _extract_timed_commands(
        self, 
        content: str, 
        timestamp_pattern: re.Pattern
    ) -> List[RawCommand]:
        """提取带时间戳的原始命令（用于排序）"""
        raw_commands = []
        matches = list(timestamp_pattern.finditer(content))
        
        if not matches:
            return []
        
        for i, match in enumerate(matches):
            timestamp = int(match.group(1))
            cmd_start = match.end()
            
            if i < len(matches) - 1:
                cmd_end = matches[i + 1].start()
            else:
                cmd_end = len(content)
            
            raw_content = content[cmd_start:cmd_end]
            raw_commands.append(RawCommand(
                timestamp=timestamp,
                raw_content=raw_content,
                start_pos=cmd_start,
                end_pos=cmd_end
            ))
        
        return raw_commands
    
    def _commands_from_raw(self, raw_commands: List[RawCommand]) -> List[CommandEntry]:
        """从原始命令数据创建CommandEntry列表"""
        entries = []
        
        for raw in raw_commands:
            cmd_content = raw.raw_content
            lines = cmd_content.split('\n')
            
            full_cmd_lines = []
            for line in lines:
                stripped = line.strip()
                if stripped:
                    full_cmd_lines.append(stripped)
            
            full_cmd_original = '\n'.join(full_cmd_lines).strip()
            
            if not full_cmd_original:
                continue
            
            processed_cmd = self._process_continuation_lines(full_cmd_lines)
            
            if processed_cmd:
                entry = self._parse_command_line(processed_cmd)
                entry.full_command = full_cmd_original
                entry.timestamp = datetime.fromtimestamp(raw.timestamp)
                entries.append(entry)
        
        return entries
    
    def _process_continuation_lines(self, lines: List[str]) -> str:
        """处理续行符（行尾\），但保留原始格式用于显示"""
        if not lines:
            return ""
        
        processed_parts = []
        for line in lines:
            if line.endswith('\\'):
                processed_parts.append(line[:-1].strip())
            else:
                processed_parts.append(line.strip())
        
        return ' '.join(processed_parts).strip()
    
    def _parse_simple_lines(self, content: str) -> List[CommandEntry]:
        """
        解析不带时间戳的简单行格式
        处理续行符（行尾\）
        """
        entries = []
        lines = content.split('\n')
        
        current_cmd_lines = []
        
        for line in lines:
            stripped = line.strip()
            
            if not stripped:
                continue
            
            if stripped.endswith('\\'):
                current_cmd_lines.append(stripped)
            else:
                current_cmd_lines.append(stripped)
                
                full_cmd_original = '\n'.join(current_cmd_lines)
                processed_cmd = self._process_continuation_lines(current_cmd_lines)
                
                if processed_cmd:
                    entry = self._parse_command_line(processed_cmd)
                    entry.full_command = full_cmd_original
                    entries.append(entry)
                
                current_cmd_lines = []
        
        if current_cmd_lines:
            full_cmd_original = '\n'.join(current_cmd_lines)
            processed_cmd = self._process_continuation_lines(current_cmd_lines)
            if processed_cmd:
                entry = self._parse_command_line(processed_cmd)
                entry.full_command = full_cmd_original
                entries.append(entry)
        
        return entries
    
    def _parse_zsh(self, content: str) -> List[CommandEntry]:
        """
        解析Zsh历史记录格式（扩展格式）
        格式: : 时间戳:持续时间;命令
        按时间戳值排序
        """
        zsh_pattern = re.compile(
            r': (\d+):(\d+);',
            re.MULTILINE
        )
        
        matches = list(zsh_pattern.finditer(content))
        
        if not matches:
            return self._parse_bash(content)
        
        raw_commands = []
        for i, match in enumerate(matches):
            timestamp = int(match.group(1))
            cmd_start = match.end()
            
            if i < len(matches) - 1:
                cmd_end = matches[i + 1].start()
            else:
                cmd_end = len(content)
            
            raw_content = content[cmd_start:cmd_end]
            raw_commands.append(RawCommand(
                timestamp=timestamp,
                raw_content=raw_content,
                start_pos=cmd_start,
                end_pos=cmd_end
            ))
        
        raw_commands.sort(key=lambda x: x.timestamp)
        return self._commands_from_raw(raw_commands)
    
    def _parse_fish(self, content: str) -> List[CommandEntry]:
        """
        解析Fish历史记录格式
        格式:
        - cmd: 命令
          when: 时间戳
          paths: ...
        """
        fish_pattern = re.compile(
            r'- cmd:\s*(.*?)\s*when:\s*(\d+)\s*(?:paths:.*?)?(?=$|- cmd:)',
            re.MULTILINE | re.DOTALL
        )
        
        raw_commands = []
        for match in fish_pattern.finditer(content):
            command = match.group(1).strip()
            timestamp = int(match.group(2))
            
            if command:
                raw_commands.append(RawCommand(
                    timestamp=timestamp,
                    raw_content=command,
                    start_pos=match.start(),
                    end_pos=match.end()
                ))
        
        if not raw_commands:
            return self._parse_bash(content)
        
        raw_commands.sort(key=lambda x: x.timestamp)
        
        entries = []
        for raw in raw_commands:
            full_cmd = raw.raw_content.strip()
            if full_cmd:
                entry = self._parse_command_line(full_cmd)
                entry.timestamp = datetime.fromtimestamp(raw.timestamp)
                entries.append(entry)
        
        return entries
    
    def _parse_command_line(self, cmd_line: str) -> CommandEntry:
        """解析命令行，提取命令和参数"""
        parts = self._split_command_line(cmd_line)
        
        command = parts[0] if parts else ""
        args = parts[1:] if len(parts) > 1 else []
        
        return CommandEntry(
            command=command,
            args=args,
            full_command=cmd_line
        )
    
    def _split_command_line(self, cmd_line: str) -> List[str]:
        """智能分割命令行，处理引号和转义字符"""
        if not cmd_line:
            return []
        
        parts = []
        current = []
        in_quote = None
        escape_next = False
        
        for char in cmd_line:
            if escape_next:
                current.append(char)
                escape_next = False
                continue
            
            if char == '\\':
                escape_next = True
                continue
            
            if char in '"\'':
                if in_quote == char:
                    in_quote = None
                elif in_quote is None:
                    in_quote = char
                else:
                    current.append(char)
                continue
            
            if char.isspace() and in_quote is None:
                if current:
                    parts.append(''.join(current))
                    current = []
                continue
            
            current.append(char)
        
        if current:
            parts.append(''.join(current))
        
        return parts


class DirectoryTracker:
    """
    目录上下文追踪器
    只支持cd命令（更可靠）
    支持directory_mappings路径别名映射
    """
    
    def __init__(self, directory_mappings: Dict[str, str] = None):
        self.current_directory = os.path.expanduser("~")
        self.directory_mappings = directory_mappings or {}
        self.previous_directory = None
    
    def process_entries(self, entries: List[CommandEntry]) -> List[CommandEntry]:
        """处理命令列表，推断每个命令的执行目录"""
        self.current_directory = os.path.expanduser("~")
        self.previous_directory = None
        
        processed_entries = []
        
        for entry in entries:
            mapped_dir = self._apply_mappings(self.current_directory)
            entry.directory = mapped_dir
            processed_entries.append(entry)
            
            self._update_directory(entry)
        
        return processed_entries
    
    def _apply_mappings(self, directory: str) -> str:
        """应用目录路径映射别名"""
        if not self.directory_mappings:
            return directory
        
        normalized_dir = os.path.normpath(directory)
        
        for pattern, alias in self.directory_mappings.items():
            normalized_pattern = os.path.normpath(pattern)
            
            if normalized_dir == normalized_pattern:
                return alias
            
            if normalized_dir.startswith(normalized_pattern + os.sep):
                relative = normalized_dir[len(normalized_pattern):].lstrip(os.sep)
                return os.path.join(alias, relative)
        
        return directory
    
    def _update_directory(self, entry: CommandEntry):
        """根据命令更新当前目录 - 只支持cd"""
        cmd = entry.command
        
        if cmd == 'cd':
            self._handle_cd(entry.args)
    
    def _handle_cd(self, args: List[str]):
        """处理cd命令"""
        old_directory = self.current_directory
        
        if not args:
            self.current_directory = os.path.expanduser("~")
            self.previous_directory = old_directory
            return
        
        target = args[0]
        
        if target == '-':
            if self.previous_directory is not None:
                temp = self.current_directory
                self.current_directory = self.previous_directory
                self.previous_directory = temp
            else:
                warnings.warn("cd -: 没有上一个目录记录", UserWarning)
        else:
            if target.startswith('~'):
                target = os.path.expanduser(target)
            elif not os.path.isabs(target):
                target = os.path.join(self.current_directory, target)
            
            self.current_directory = os.path.normpath(target)
            self.previous_directory = old_directory


COMPLEX_COMMANDS = {'for', 'if', 'while', 'case', 'select', 'until', 'function', '{', '['}


class CommandAnalyzer:
    """命令分析器，统计频率和模式"""
    
    def __init__(
        self, 
        preserve_arg_values: bool = False,
        path_replace_level: PathReplaceLevel = PathReplaceLevel.FULL
    ):
        self.command_stats: Dict[str, CommandStats] = {}
        self.directory_stats: Dict[str, DirectoryStats] = {}
        self.preserve_arg_values = preserve_arg_values
        self.path_replace_level = path_replace_level
    
    def analyze(self, entries: List[CommandEntry]) -> Tuple[Dict[str, CommandStats], Dict[str, DirectoryStats]]:
        """分析命令记录"""
        self.command_stats.clear()
        self.directory_stats.clear()
        
        for entry in entries:
            self._update_command_stats(entry)
            self._update_directory_stats(entry)
        
        return self.command_stats, self.directory_stats
    
    def _update_command_stats(self, entry: CommandEntry):
        """更新单条命令的统计"""
        cmd = entry.command
        if cmd not in self.command_stats:
            self.command_stats[cmd] = CommandStats(command=cmd)
        
        stats = self.command_stats[cmd]
        stats.count += 1
        
        if cmd in COMPLEX_COMMANDS:
            stats.arg_combos['<complex command>'] += 1
        else:
            arg_key = self._get_arg_key(entry.args)
            if arg_key:
                stats.arg_combos[arg_key] += 1
        
        if entry.directory:
            stats.directories[entry.directory] += 1
    
    def _update_directory_stats(self, entry: CommandEntry):
        """更新目录上下文统计"""
        if entry.directory:
            directory = entry.directory
            if directory not in self.directory_stats:
                self.directory_stats[directory] = DirectoryStats(directory=directory)
            
            dir_stats = self.directory_stats[directory]
            cmd = entry.command
            if cmd not in dir_stats.commands:
                dir_stats.commands[cmd] = 0
            dir_stats.commands[cmd] += 1
    
    def _get_arg_key(self, args: List[str]) -> str:
        """生成参数组合的键"""
        if not args:
            return ""
        
        if self.preserve_arg_values:
            return ' '.join(args)
        
        processed_args = []
        for arg in args:
            if arg.startswith('-'):
                processed_args.append(arg)
            elif re.match(r'^[\d.]+$', arg):
                processed_args.append('<number>')
            elif re.match(r'^https?://', arg):
                processed_args.append('<url>')
            elif '/' in arg or '\\' in arg:
                processed_args.append(self._process_path_arg(arg))
            elif re.match(r'^[a-zA-Z_][a-zA-Z0-9_]*$', arg):
                processed_args.append(arg)
            else:
                processed_args.append('<value>')
        
        return ' '.join(processed_args)
    
    def _process_path_arg(self, arg: str) -> str:
        """根据替换级别处理路径参数"""
        if self.path_replace_level == PathReplaceLevel.NONE:
            return arg
        elif self.path_replace_level == PathReplaceLevel.KEEP_BASENAME:
            basename = os.path.basename(arg.rstrip('/\\'))
            return f'<path>/{basename}' if basename else '<path>'
        elif self.path_replace_level == PathReplaceLevel.KEEP_LAST_TWO:
            parts = [p for p in re.split(r'[\\/]+', arg.rstrip('/\\')) if p]
            if len(parts) >= 2:
                return f'<path>/{parts[-2]}/{parts[-1]}'
            elif len(parts) == 1:
                return f'<path>/{parts[0]}'
            else:
                return '<path>'
        else:
            return '<path>'
    
    def get_sorted_commands(self, limit: int = None) -> List[Tuple[str, CommandStats]]:
        """获取按频率排序的命令列表"""
        sorted_items = sorted(
            self.command_stats.items(),
            key=lambda x: x[1].count,
            reverse=True
        )
        
        if limit:
            sorted_items = sorted_items[:limit]
        
        return sorted_items
    
    def get_sorted_directories(self) -> List[Tuple[str, DirectoryStats]]:
        """获取按命令数量排序的目录列表"""
        return sorted(
            self.directory_stats.items(),
            key=lambda x: sum(x[1].commands.values()),
            reverse=True
        )


class OutputGenerator:
    """输出生成器，支持Markdown和HTML格式"""
    
    def __init__(self, command_limit: int = 20, arg_limit: int = 5):
        self.command_limit = command_limit
        self.arg_limit = arg_limit
    
    def generate_markdown(
        self,
        command_stats: Dict[str, CommandStats],
        directory_stats: Dict[str, DirectoryStats],
        title: str = "命令速查表"
    ) -> str:
        """生成Markdown格式的速查表"""
        lines = []
        
        lines.append(f"# {title}")
        lines.append(f"生成时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        lines.append("")
        
        lines.append("## 高频命令统计")
        lines.append("")
        lines.append("| 排名 | 命令 | 使用次数 | 常用参数组合 |")
        lines.append("|------|------|----------|--------------|")
        
        analyzer = CommandAnalyzer()
        analyzer.command_stats = command_stats
        sorted_commands = analyzer.get_sorted_commands(self.command_limit)
        
        for rank, (cmd, stats) in enumerate(sorted_commands, 1):
            top_args = sorted(stats.arg_combos.items(), key=lambda x: x[1], reverse=True)[:self.arg_limit]
            args_str = "<br>".join([f"- `{arg}` ({count}次)" for arg, count in top_args]) if top_args else "无"
            
            lines.append(f"| {rank} | `{cmd}` | {stats.count} | {args_str} |")
        
        lines.append("")
        
        if directory_stats:
            lines.append("## 按目录上下文分组")
            lines.append("")
            
            for dir_name, dir_stats in sorted(
                directory_stats.items(),
                key=lambda x: sum(x[1].commands.values()),
                reverse=True
            ):
                total_commands = sum(dir_stats.commands.values())
                lines.append(f"### {dir_name}")
                lines.append(f"总计命令: {total_commands}")
                lines.append("")
                lines.append("| 命令 | 使用次数 |")
                lines.append("|------|----------|")
                
                sorted_dir_cmds = sorted(dir_stats.commands.items(), key=lambda x: x[1], reverse=True)
                
                for cmd, count in sorted_dir_cmds:
                    lines.append(f"| `{cmd}` | {count} |")
                
                lines.append("")
        
        lines.append("## 使用说明")
        lines.append("")
        lines.append("此速查表基于您的Shell历史记录自动生成，按使用频率排序。")
        lines.append("高频命令优先显示，帮助您快速回顾常用命令及其参数组合。")
        
        return '\n'.join(lines)
    
    def generate_html(
        self,
        command_stats: Dict[str, CommandStats],
        directory_stats: Dict[str, DirectoryStats],
        title: str = "命令速查表"
    ) -> str:
        """生成HTML格式的速查表"""
        html_parts = []
        
        html_parts.append('<!DOCTYPE html>')
        html_parts.append('<html lang="zh-CN">')
        html_parts.append('<head>')
        html_parts.append(f'<meta charset="UTF-8">')
        html_parts.append(f'<title>{title}</title>')
        html_parts.append('<style>')
        html_parts.append('''
            body {
                font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
                line-height: 1.6;
                color: #333;
                max-width: 1200px;
                margin: 0 auto;
                padding: 20px;
                background-color: #f5f5f5;
            }
            h1, h2, h3 {
                color: #2c3e50;
                border-bottom: 2px solid #3498db;
                padding-bottom: 10px;
            }
            h1 {
                text-align: center;
                font-size: 2.5em;
            }
            .meta {
                text-align: center;
                color: #7f8c8d;
                margin-bottom: 30px;
            }
            table {
                width: 100%;
                border-collapse: collapse;
                margin: 20px 0;
                background-color: white;
                box-shadow: 0 2px 5px rgba(0,0,0,0.1);
            }
            th, td {
                padding: 12px 15px;
                text-align: left;
                border-bottom: 1px solid #ddd;
            }
            th {
                background-color: #3498db;
                color: white;
                font-weight: bold;
            }
            tr:hover {
                background-color: #f8f9fa;
            }
            code {
                background-color: #f8f9fa;
                padding: 2px 6px;
                border-radius: 4px;
                font-family: "SFMono-Regular", Consolas, "Liberation Mono", Menlo, monospace;
                color: #e74c3c;
            }
            .directory-section {
                background-color: white;
                padding: 20px;
                margin: 20px 0;
                border-radius: 8px;
                box-shadow: 0 2px 5px rgba(0,0,0,0.1);
            }
            .arg-list {
                list-style-type: none;
                padding: 0;
                margin: 0;
            }
            .arg-list li {
                margin: 4px 0;
                padding: 4px 8px;
                background-color: #f8f9fa;
                border-radius: 4px;
            }
            .rank {
                font-weight: bold;
                font-size: 1.1em;
                color: #3498db;
            }
        ''')
        html_parts.append('</style>')
        html_parts.append('</head>')
        html_parts.append('<body>')
        
        html_parts.append(f'<h1>{title}</h1>')
        html_parts.append(f'<div class="meta">生成时间: {datetime.now().strftime("%Y-%m-%d %H:%M:%S")}</div>')
        
        html_parts.append('<h2>高频命令统计</h2>')
        html_parts.append('<table>')
        html_parts.append('<tr><th>排名</th><th>命令</th><th>使用次数</th><th>常用参数组合</th></tr>')
        
        analyzer = CommandAnalyzer()
        analyzer.command_stats = command_stats
        sorted_commands = analyzer.get_sorted_commands(self.command_limit)
        
        for rank, (cmd, stats) in enumerate(sorted_commands, 1):
            top_args = sorted(stats.arg_combos.items(), key=lambda x: x[1], reverse=True)[:self.arg_limit]
            
            if top_args:
                args_html = '<ul class="arg-list">'
                for arg, count in top_args:
                    args_html += f'<li><code>{arg}</code> ({count}次)</li>'
                args_html += '</ul>'
            else:
                args_html = '无'
            
            html_parts.append(f'<tr><td class="rank">{rank}</td><td><code>{cmd}</code></td><td>{stats.count}</td><td>{args_html}</td></tr>')
        
        html_parts.append('</table>')
        
        if directory_stats:
            html_parts.append('<h2>按目录上下文分组</h2>')
            
            for dir_name, dir_stats in sorted(
                directory_stats.items(),
                key=lambda x: sum(x[1].commands.values()),
                reverse=True
            ):
                total_commands = sum(dir_stats.commands.values())
                html_parts.append(f'<div class="directory-section">')
                html_parts.append(f'<h3>{dir_name}</h3>')
                html_parts.append(f'<p>总计命令: <strong>{total_commands}</strong></p>')
                html_parts.append('<table>')
                html_parts.append('<tr><th>命令</th><th>使用次数</th></tr>')
                
                sorted_dir_cmds = sorted(dir_stats.commands.items(), key=lambda x: x[1], reverse=True)
                
                for cmd, count in sorted_dir_cmds:
                    html_parts.append(f'<tr><td><code>{cmd}</code></td><td>{count}</td></tr>')
                
                html_parts.append('</table>')
                html_parts.append('</div>')
        
        html_parts.append('<h2>使用说明</h2>')
        html_parts.append('<p>此速查表基于您的Shell历史记录自动生成，按使用频率排序。</p>')
        html_parts.append('<p>高频命令优先显示，帮助您快速回顾常用命令及其参数组合。</p>')
        
        html_parts.append('</body>')
        html_parts.append('</html>')
        
        return '\n'.join(html_parts)


class Config:
    """配置类"""
    
    def __init__(self):
        self.ignore_commands: List[str] = DEFAULT_IGNORE_COMMANDS.copy()
        self.directory_mappings: Dict[str, str] = {}
    
    @classmethod
    def from_file(cls, config_file: str) -> 'Config':
        """从配置文件加载"""
        config = cls()
        
        try:
            with open(config_file, 'r', encoding='utf-8') as f:
                data = json.load(f)
            
            if 'ignore_commands' in data:
                config.ignore_commands = data['ignore_commands']
            
            if 'directory_mappings' in data:
                config.directory_mappings = data['directory_mappings']
                
        except (json.JSONDecodeError, IOError) as e:
            print(f"警告: 无法加载配置文件 {config_file}: {e}", file=sys.stderr)
        
        return config
    
    def save(self, config_file: str):
        """保存配置到文件"""
        data = {
            'ignore_commands': self.ignore_commands,
            'directory_mappings': self.directory_mappings
        }
        
        with open(config_file, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2, ensure_ascii=False)


def detect_shell_type_by_filename(file_path: str) -> Optional[str]:
    """根据文件名检测Shell类型"""
    filename = os.path.basename(file_path).lower()
    
    if 'zsh' in filename:
        return 'zsh'
    elif 'fish' in filename:
        return 'fish'
    elif 'bash' in filename or filename == '.history':
        return 'bash'
    
    return None


def detect_output_format(output_path: str) -> Optional[str]:
    """根据文件后缀检测输出格式，不认识返回None"""
    if not output_path:
        return None
    
    ext = os.path.splitext(output_path)[1].lower()
    
    if ext in ['.md', '.markdown']:
        return 'markdown'
    elif ext in ['.html', '.htm']:
        return 'html'
    
    return None


def filter_entries(
    entries: List[CommandEntry], 
    ignore_patterns: List[str]
) -> List[CommandEntry]:
    """过滤掉应该忽略的命令（支持正则表达式，使用match从头匹配）"""
    if not ignore_patterns:
        return entries
    
    compiled_patterns = []
    for pattern in ignore_patterns:
        try:
            compiled_patterns.append(re.compile(pattern))
        except re.error as e:
            print(f"警告: 忽略模式 '{pattern}' 不是有效的正则表达式: {e}", file=sys.stderr)
    
    def should_ignore(entry: CommandEntry) -> bool:
        cmd_base = entry.command
        for pattern in compiled_patterns:
            if pattern.match(cmd_base) or pattern.match(entry.full_command):
                return True
        return False
    
    return [entry for entry in entries if not should_ignore(entry)]


def parse_path_replace_level(value: str) -> PathReplaceLevel:
    """解析路径替换级别参数"""
    try:
        return PathReplaceLevel(value.lower())
    except ValueError:
        raise argparse.ArgumentTypeError(
            f"无效的路径替换级别: {value}。可选值: {', '.join([l.value for l in PathReplaceLevel])}"
        )


def main():
    """主函数"""
    parser = argparse.ArgumentParser(
        description='分析Shell历史记录，生成命令速查表',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog='''
示例用法:
  python cmd_cheat_sheet.py ~/.bash_history -o cheat_sheet.md
  python cmd_cheat_sheet.py ~/.zsh_history -o cheat_sheet.html --shell zsh
  python cmd_cheat_sheet.py history.txt --ignore-add cat man --top 30
  python cmd_cheat_sheet.py history.txt --preserve-args --path-replace basename

忽略命令说明:
  --ignore 参数指定的命令会完全覆盖默认值和配置文件
  --ignore-add 参数会追加到当前忽略列表
  忽略模式支持正则表达式（使用match从头匹配），如:
    --ignore 'git'  忽略git命令
    --ignore 'git.*'  忽略git及其子命令
    --ignore 'cd|ls|pwd'  忽略cd、ls、pwd
    --ignore '^git$'  精确匹配git命令
        '''
    )
    
    parser.add_argument('history_file', help='Shell历史记录文件路径')
    parser.add_argument('-o', '--output', help='输出文件路径 (默认: 标准输出)')
    parser.add_argument('--format', choices=['markdown', 'html', 'md', 'htm'], 
                        help='输出格式 (默认: 根据文件后缀自动检测)')
    parser.add_argument('--ignore', nargs='+', default=[],
                        help='忽略的命令列表 (支持正则，完全覆盖默认值)')
    parser.add_argument('--ignore-add', nargs='+', default=[],
                        help='追加忽略的命令 (支持正则，追加到当前列表)')
    parser.add_argument('--no-default-ignore', action='store_true',
                        help='不使用默认的忽略列表')
    parser.add_argument('--top', type=int, default=20,
                        help='显示前N个高频命令 (默认: 20)')
    parser.add_argument('--args-top', type=int, default=5,
                        help='每个命令显示前N个参数组合 (默认: 5)')
    parser.add_argument('--shell', choices=['bash', 'zsh', 'fish'],
                        help='指定Shell类型 (必须指定，或通过文件名自动检测)')
    parser.add_argument('--no-directory-tracking', action='store_true',
                        help='禁用目录上下文追踪')
    parser.add_argument('--title', default='命令速查表',
                        help='生成的速查表标题 (默认: 命令速查表)')
    parser.add_argument('--config', help='配置文件路径')
    parser.add_argument('--preserve-args', action='store_true',
                        help='保留参数具体值 (不替换为<url>, <path>等占位符)')
    parser.add_argument('--path-replace', type=parse_path_replace_level, 
                        default=PathReplaceLevel.FULL,
                        help='路径替换级别: full(全替换), basename(保留文件名), last_two(保留最后两级), none(不替换)')
    
    args = parser.parse_args()
    
    config = Config()
    if args.config:
        config = Config.from_file(args.config)
    
    ignore_commands = []
    if not args.no_default_ignore:
        ignore_commands.extend(config.ignore_commands)
    
    if args.ignore:
        ignore_commands = args.ignore
        if args.ignore_add:
            print("警告: --ignore 和 --ignore-add 同时使用，--ignore-add 被忽略", file=sys.stderr)
    elif args.ignore_add:
        ignore_commands.extend(args.ignore_add)
    
    shell_type = args.shell
    if not shell_type:
        shell_type = detect_shell_type_by_filename(args.history_file)
    
    if not shell_type:
        print("错误: 无法自动检测Shell类型，请使用 --shell 参数指定 (bash/zsh/fish)", file=sys.stderr)
        return 1
    
    history_parser = HistoryParser()
    
    try:
        with open(args.history_file, 'r', encoding='utf-8', errors='replace') as f:
            content = f.read()
    except IOError as e:
        print(f"错误: 无法读取历史文件 {args.history_file}: {e}", file=sys.stderr)
        return 1
    
    try:
        entries = history_parser.parse(content, shell_type)
    except ValueError as e:
        print(f"错误: {e}", file=sys.stderr)
        return 1
    
    if not args.no_directory_tracking:
        dir_tracker = DirectoryTracker(config.directory_mappings)
        entries = dir_tracker.process_entries(entries)
    
    entries = filter_entries(entries, ignore_commands)
    
    analyzer = CommandAnalyzer(
        preserve_arg_values=args.preserve_args,
        path_replace_level=args.path_replace
    )
    command_stats, directory_stats = analyzer.analyze(entries)
    
    if args.format:
        output_format = args.format.lower()
    else:
        output_format = detect_output_format(args.output)
        
        if output_format is None and args.output:
            print(f"错误: 无法识别输出文件格式，请使用 --format 参数指定 (markdown/html)", file=sys.stderr)
            return 1
        elif output_format is None:
            output_format = 'markdown'
    
    output_gen = OutputGenerator(command_limit=args.top, arg_limit=args.args_top)
    
    if output_format in ['md', 'markdown']:
        output_content = output_gen.generate_markdown(
            command_stats, directory_stats, args.title
        )
    else:
        output_content = output_gen.generate_html(
            command_stats, directory_stats, args.title
        )
    
    if args.output:
        try:
            with open(args.output, 'w', encoding='utf-8') as f:
                f.write(output_content)
            print(f"速查表已生成: {args.output}")
        except IOError as e:
            print(f"错误: 无法写入输出文件 {args.output}: {e}", file=sys.stderr)
            return 1
    else:
        print(output_content)
    
    return 0


if __name__ == '__main__':
    exit(main())
