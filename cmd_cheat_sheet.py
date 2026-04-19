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
from datetime import datetime
from typing import Dict, List, Optional, Tuple, Any
from dataclasses import dataclass, field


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


class HistoryParser:
    """Shell历史记录解析器"""
    
    def __init__(self, ignore_patterns: List[str] = None):
        self.ignore_patterns = ignore_patterns or []
        self._compile_ignore_patterns()
    
    def _compile_ignore_patterns(self):
        """编译忽略模式为正则表达式"""
        self.compiled_ignore = [re.compile(pattern) for pattern in self.ignore_patterns]
    
    def should_ignore(self, command: str) -> bool:
        """检查命令是否应该被忽略"""
        cmd_base = command.split()[0] if command.split() else ""
        for pattern in self.compiled_ignore:
            if pattern.match(cmd_base) or pattern.match(command):
                return True
        return False
    
    def parse_bash_history(self, content: str) -> List[CommandEntry]:
        """解析Bash历史记录格式"""
        entries = []
        lines = content.split('\n')
        i = 0
        
        timestamp_pattern = re.compile(r'^#\s*(\d+)$')
        
        while i < len(lines):
            line = lines[i].strip()
            
            if not line:
                i += 1
                continue
            
            timestamp_match = timestamp_pattern.match(line)
            if timestamp_match:
                timestamp = datetime.fromtimestamp(int(timestamp_match.group(1)))
                i += 1
                if i < len(lines):
                    cmd_line = lines[i].strip()
                    if cmd_line:
                        entry = self._parse_command_line(cmd_line)
                        entry.timestamp = timestamp
                        entries.append(entry)
            elif line and not line.startswith('#'):
                entry = self._parse_command_line(line)
                entries.append(entry)
            
            i += 1
        
        return entries
    
    def parse_zsh_history(self, content: str) -> List[CommandEntry]:
        """解析Zsh历史记录格式（扩展格式）"""
        entries = []
        
        zsh_pattern = re.compile(
            r': (\d+):(\d+);(.*?)(?=$|: \d+:\d+;)',
            re.MULTILINE | re.DOTALL
        )
        
        for match in zsh_pattern.finditer(content):
            timestamp = datetime.fromtimestamp(int(match.group(1)))
            command = match.group(3).strip()
            
            if command:
                entry = self._parse_command_line(command)
                entry.timestamp = timestamp
                entries.append(entry)
        
        if not entries:
            entries = self.parse_bash_history(content)
        
        return entries
    
    def parse_fish_history(self, content: str) -> List[CommandEntry]:
        """解析Fish历史记录格式"""
        entries = []
        
        fish_pattern = re.compile(
            r'- cmd: (.*?)\s*when: (\d+)\s*paths:',
            re.MULTILINE | re.DOTALL
        )
        
        for match in fish_pattern.finditer(content):
            command = match.group(1).strip()
            timestamp = datetime.fromtimestamp(int(match.group(2)))
            
            if command:
                entry = self._parse_command_line(command)
                entry.timestamp = timestamp
                entries.append(entry)
        
        if not entries:
            entries = self.parse_bash_history(content)
        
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


class CommandAnalyzer:
    """命令分析器，统计频率和模式"""
    
    def __init__(self):
        self.command_stats: Dict[str, CommandStats] = {}
        self.directory_stats: Dict[str, DirectoryStats] = {}
    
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
        
        processed_args = []
        for arg in args:
            if arg.startswith('-'):
                processed_args.append(arg)
            elif re.match(r'^[\d.]+$', arg):
                processed_args.append('<number>')
            elif '/' in arg or '\\' in arg:
                processed_args.append('<path>')
            elif re.match(r'^[a-zA-Z_][a-zA-Z0-9_]*$', arg):
                processed_args.append(arg)
            else:
                processed_args.append('<value>')
        
        return ' '.join(processed_args)
    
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


class DirectoryContextTracker:
    """目录上下文追踪器，分析cd命令来推断目录变化"""
    
    def __init__(self):
        self.current_directory = os.path.expanduser("~")
        self.directory_stack = [self.current_directory]
    
    def process_entries(self, entries: List[CommandEntry]) -> List[CommandEntry]:
        """处理命令列表，推断每个命令的执行目录"""
        self.current_directory = os.path.expanduser("~")
        self.directory_stack = [self.current_directory]
        
        processed_entries = []
        
        for entry in entries:
            entry.directory = self.current_directory
            processed_entries.append(entry)
            
            self._update_directory(entry)
        
        return processed_entries
    
    def _update_directory(self, entry: CommandEntry):
        """根据命令更新当前目录"""
        cmd = entry.command
        
        if cmd == 'cd':
            self._handle_cd(entry.args)
        elif cmd == 'pushd':
            self._handle_pushd(entry.args)
        elif cmd == 'popd':
            self._handle_popd()
    
    def _handle_cd(self, args: List[str]):
        """处理cd命令"""
        if not args:
            self.current_directory = os.path.expanduser("~")
            return
        
        target = args[0]
        
        if target == '-':
            if len(self.directory_stack) >= 2:
                self.current_directory = self.directory_stack[-2]
        else:
            if target.startswith('~'):
                target = os.path.expanduser(target)
            elif not os.path.isabs(target):
                target = os.path.join(self.current_directory, target)
            
            self.current_directory = os.path.normpath(target)
        
        self.directory_stack.append(self.current_directory)
    
    def _handle_pushd(self, args: List[str]):
        """处理pushd命令"""
        if args:
            target = args[0]
            if target.startswith('~'):
                target = os.path.expanduser(target)
            elif not os.path.isabs(target):
                target = os.path.join(self.current_directory, target)
            
            self.current_directory = os.path.normpath(target)
        
        self.directory_stack.append(self.current_directory)
    
    def _handle_popd(self):
        """处理popd命令"""
        if len(self.directory_stack) > 1:
            self.directory_stack.pop()
            self.current_directory = self.directory_stack[-1]


class ConfigManager:
    """配置管理器"""
    
    DEFAULT_IGNORE = ['cd', 'ls', 'pwd', 'echo', 'exit', 'clear', 'history']
    
    def __init__(self, config_file: str = None):
        self.config_file = config_file
        self.ignore_patterns: List[str] = self.DEFAULT_IGNORE.copy()
        self.custom_dir_mappings: Dict[str, str] = {}
        
        if config_file and os.path.exists(config_file):
            self._load_config(config_file)
    
    def _load_config(self, config_file: str):
        """从文件加载配置"""
        try:
            with open(config_file, 'r', encoding='utf-8') as f:
                config = json.load(f)
            
            if 'ignore_commands' in config:
                self.ignore_patterns = config['ignore_commands']
            
            if 'directory_mappings' in config:
                self.custom_dir_mappings = config['directory_mappings']
                
        except (json.JSONDecodeError, IOError) as e:
            print(f"警告: 无法加载配置文件 {config_file}: {e}")
    
    def save(self, config_file: str = None):
        """保存配置到文件"""
        target_file = config_file or self.config_file
        if not target_file:
            raise ValueError("未指定配置文件路径")
        
        config = {
            'ignore_commands': self.ignore_patterns,
            'directory_mappings': self.custom_dir_mappings
        }
        
        with open(target_file, 'w', encoding='utf-8') as f:
            json.dump(config, f, indent=2, ensure_ascii=False)


def filter_entries(entries: List[CommandEntry], ignore_patterns: List[str]) -> List[CommandEntry]:
    """过滤掉应该忽略的命令"""
    if not ignore_patterns:
        return entries
    
    parser = HistoryParser(ignore_patterns)
    return [entry for entry in entries if not parser.should_ignore(entry.full_command)]


def main():
    """主函数"""
    parser = argparse.ArgumentParser(
        description='分析Shell历史记录，生成命令速查表',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog='''
示例用法:
  python cmd_cheat_sheet.py ~/.bash_history -o cheat_sheet.md
  python cmd_cheat_sheet.py ~/.zsh_history -o cheat_sheet.html --format html
  python cmd_cheat_sheet.py history.txt --ignore cd ls pwd --top 30
        '''
    )
    
    parser.add_argument('history_file', help='Shell历史记录文件路径')
    parser.add_argument('-o', '--output', help='输出文件路径 (默认: 标准输出)')
    parser.add_argument('--format', choices=['markdown', 'html', 'md', 'htm'], 
                        default='markdown', help='输出格式 (默认: markdown)')
    parser.add_argument('--ignore', nargs='+', default=[],
                        help='额外忽略的命令列表')
    parser.add_argument('--no-default-ignore', action='store_true',
                        help='不使用默认的忽略列表')
    parser.add_argument('--top', type=int, default=20,
                        help='显示前N个高频命令 (默认: 20)')
    parser.add_argument('--args-top', type=int, default=5,
                        help='每个命令显示前N个参数组合 (默认: 5)')
    parser.add_argument('--shell', choices=['bash', 'zsh', 'fish', 'auto'],
                        default='auto', help='指定Shell类型 (默认: 自动检测)')
    parser.add_argument('--no-directory-tracking', action='store_true',
                        help='禁用目录上下文追踪')
    parser.add_argument('--title', default='命令速查表',
                        help='生成的速查表标题 (默认: 命令速查表)')
    parser.add_argument('--config', help='配置文件路径')
    
    args = parser.parse_args()
    
    config_manager = ConfigManager(args.config)
    
    ignore_patterns = []
    if not args.no_default_ignore:
        ignore_patterns.extend(config_manager.ignore_patterns)
    ignore_patterns.extend(args.ignore)
    
    history_parser = HistoryParser([])
    
    try:
        with open(args.history_file, 'r', encoding='utf-8', errors='replace') as f:
            content = f.read()
    except IOError as e:
        print(f"错误: 无法读取历史文件 {args.history_file}: {e}")
        return 1
    
    shell_type = args.shell
    if shell_type == 'auto':
        shell_type = detect_shell_type(args.history_file)
    
    if shell_type == 'bash':
        entries = history_parser.parse_bash_history(content)
    elif shell_type == 'zsh':
        entries = history_parser.parse_zsh_history(content)
    elif shell_type == 'fish':
        entries = history_parser.parse_fish_history(content)
    else:
        entries = history_parser.parse_bash_history(content)
    
    if not args.no_directory_tracking:
        dir_tracker = DirectoryContextTracker()
        entries = dir_tracker.process_entries(entries)
    
    entries = filter_entries(entries, ignore_patterns)
    
    analyzer = CommandAnalyzer()
    command_stats, directory_stats = analyzer.analyze(entries)
    
    output_gen = OutputGenerator(command_limit=args.top, arg_limit=args.args_top)
    
    output_format = args.format.lower()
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
            print(f"错误: 无法写入输出文件 {args.output}: {e}")
            return 1
    else:
        print(output_content)
    
    return 0


def detect_shell_type(file_path: str) -> str:
    """根据文件名检测Shell类型"""
    filename = os.path.basename(file_path).lower()
    
    if 'zsh' in filename:
        return 'zsh'
    elif 'fish' in filename:
        return 'fish'
    elif 'bash' in filename or filename == '.history':
        return 'bash'
    
    return 'bash'


if __name__ == '__main__':
    exit(main())
