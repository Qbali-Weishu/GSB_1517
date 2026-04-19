#!/usr/bin/env python3
"""
测试脚本：验证命令行速查表工具的功能
使用构造的Shell历史记录样本进行测试
"""

import os
import sys
import tempfile
import unittest
from unittest.mock import patch
from io import StringIO

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from cmd_cheat_sheet import (
    HistoryParser,
    CommandAnalyzer,
    DirectoryTracker,
    OutputGenerator,
    Config,
    CommandEntry,
    filter_entries,
    detect_shell_type_by_filename,
    detect_output_format,
    PathReplaceLevel,
    DEFAULT_IGNORE_COMMANDS,
)


class TestHistoryParser(unittest.TestCase):
    """测试历史记录解析器"""

    def setUp(self):
        """设置测试环境"""
        self.parser = HistoryParser()

    def test_parse_bash_with_timestamps(self):
        """测试解析带时间戳的Bash历史记录"""
        content = """# 1713500000
npm install
# 1713500010
git status
"""
        entries = self.parser.parse(content, 'bash')
        self.assertEqual(len(entries), 2)
        self.assertEqual(entries[0].command, 'npm')
        self.assertEqual(entries[1].command, 'git')

    def test_parse_bash_without_timestamps(self):
        """测试解析不带时间戳的Bash历史记录"""
        content = """npm install
git status
pip install django
"""
        entries = self.parser.parse(content, 'bash')
        self.assertEqual(len(entries), 3)
        self.assertEqual(entries[0].command, 'npm')
        self.assertEqual(entries[1].command, 'git')
        self.assertEqual(entries[2].command, 'pip')

    def test_parse_multiline_command_by_timestamp(self):
        """测试按时间戳边界解析跨行命令"""
        content = """# 1713500000
npm install \
react \
vue
# 1713500010
git status
"""
        entries = self.parser.parse(content, 'bash')
        self.assertEqual(len(entries), 2)
        self.assertEqual(entries[0].command, 'npm')
        self.assertEqual(entries[1].command, 'git')

    def test_multiline_command_preserves_format(self):
        """测试多行命令保留原始格式"""
        content = """# 1713500000
for i in 1 2 3
do
  echo $i
done
# 1713500010
git status
"""
        entries = self.parser.parse(content, 'bash')
        self.assertEqual(len(entries), 2)
        self.assertIn('for i in 1 2 3', entries[0].full_command)
        self.assertIn('do', entries[0].full_command)
        self.assertIn('echo $i', entries[0].full_command)
        self.assertIn('done', entries[0].full_command)

    def test_parse_zsh_history_format(self):
        """测试解析Zsh历史记录格式"""
        content = """: 1713500000:0;npm install
: 1713500010:0;git status
: 1713500020:0;pip install django
"""
        entries = self.parser.parse(content, 'zsh')
        self.assertEqual(len(entries), 3)
        self.assertEqual(entries[0].command, 'npm')
        self.assertEqual(entries[1].command, 'git')

    def test_parse_zsh_multiline(self):
        """测试解析Zsh跨行命令（按时间戳边界）"""
        content = """: 1713500000:0;npm install react vue
: 1713500010:0;git status
"""
        entries = self.parser.parse(content, 'zsh')
        self.assertEqual(len(entries), 2)

    def test_timestamps_out_of_order_are_sorted(self):
        """测试乱序的时间戳会被排序"""
        content = """# 1713500100
third command
# 1713500000
first command
# 1713500050
second command
"""
        entries = self.parser.parse(content, 'bash')
        self.assertEqual(len(entries), 3)
        self.assertEqual(entries[0].command, 'first')
        self.assertEqual(entries[1].command, 'second')
        self.assertEqual(entries[2].command, 'third')

    def test_parse_fish_history_format(self):
        """测试解析Fish历史记录格式"""
        content = """- cmd: npm install
  when: 1713500000
  paths:
- cmd: git status
  when: 1713500010
  paths:
"""
        entries = self.parser.parse(content, 'fish')
        self.assertEqual(len(entries), 2)
        self.assertEqual(entries[0].command, 'npm')
        self.assertEqual(entries[1].command, 'git')

    def test_ignore_patterns_via_filter(self):
        """测试通过filter_entries过滤命令"""
        content = """cd /home
ls -la
npm install
pwd
git status
"""
        entries = self.parser.parse(content, 'bash')
        self.assertEqual(len(entries), 5)
        
        ignore_patterns = ['cd', 'ls', 'pwd']
        filtered = filter_entries(entries, ignore_patterns)
        
        self.assertEqual(len(filtered), 2)
        self.assertEqual(filtered[0].command, 'npm')
        self.assertEqual(filtered[1].command, 'git')

    def test_ignore_patterns_with_regex(self):
        """测试忽略模式支持正则表达式（使用match从头匹配）"""
        content = """git status
git commit -m test
git push
npm install
docker run
"""
        entries = self.parser.parse(content, 'bash')
        self.assertEqual(len(entries), 5)
        
        ignore_patterns = ['git']
        filtered = filter_entries(entries, ignore_patterns)
        
        self.assertEqual(len(filtered), 2)
        self.assertEqual(filtered[0].command, 'npm')
        self.assertEqual(filtered[1].command, 'docker')

    def test_ignore_patterns_match_not_search(self):
        """测试正则使用match而非search（从头匹配）"""
        content = """git status
mygittool something
git push
"""
        entries = self.parser.parse(content, 'bash')
        self.assertEqual(len(entries), 3)
        
        ignore_patterns = ['git']
        filtered = filter_entries(entries, ignore_patterns)
        
        self.assertEqual(len(filtered), 1)
        self.assertEqual(filtered[0].command, 'mygittool')

    def test_ignore_patterns_regex_with_dot_star(self):
        """测试正则表达式使用.*匹配子命令"""
        content = """git status
git commit -m test
npm install
"""
        entries = self.parser.parse(content, 'bash')
        self.assertEqual(len(entries), 3)
        
        ignore_patterns = ['git.*']
        filtered = filter_entries(entries, ignore_patterns)
        
        self.assertEqual(len(filtered), 1)
        self.assertEqual(filtered[0].command, 'npm')

    def test_invalid_shell_type(self):
        """测试无效的Shell类型"""
        with self.assertRaises(ValueError):
            self.parser.parse("npm install", 'invalid_shell')

    def test_command_line_splitting(self):
        """测试命令行参数分割"""
        test_cases = [
            ('npm install react', ['npm', 'install', 'react']),
            ('git commit -m "Update features"', ['git', 'commit', '-m', 'Update features']),
            ("git config --global user.name 'John Doe'", ['git', 'config', '--global', 'user.name', 'John Doe']),
            ('docker run -p 8080:80 myapp', ['docker', 'run', '-p', '8080:80', 'myapp']),
        ]

        for cmd_line, expected in test_cases:
            with self.subTest(cmd_line=cmd_line):
                entry = self.parser._parse_command_line(cmd_line)
                parts = [entry.command] + entry.args
                self.assertEqual(parts, expected)


class TestCommandAnalyzer(unittest.TestCase):
    """测试命令分析器"""

    def setUp(self):
        """设置测试环境"""
        self.analyzer = CommandAnalyzer()

    def create_entry(self, command: str, args: list = None, directory: str = None) -> CommandEntry:
        """创建测试用的命令条目"""
        return CommandEntry(
            command=command,
            args=args or [],
            full_command=command + (' ' + ' '.join(args) if args else ''),
            directory=directory
        )

    def test_basic_frequency_count(self):
        """测试基础频率统计"""
        entries = [
            self.create_entry('npm', ['install']),
            self.create_entry('npm', ['run', 'dev']),
            self.create_entry('npm', ['run', 'dev']),
            self.create_entry('git', ['status']),
            self.create_entry('git', ['status']),
            self.create_entry('git', ['status']),
            self.create_entry('pip', ['install', 'django']),
        ]

        command_stats, _ = self.analyzer.analyze(entries)

        self.assertEqual(command_stats['npm'].count, 3)
        self.assertEqual(command_stats['git'].count, 3)
        self.assertEqual(command_stats['pip'].count, 1)

    def test_sorted_commands(self):
        """测试命令排序"""
        entries = [
            self.create_entry('git', ['status']),
            self.create_entry('git', ['status']),
            self.create_entry('git', ['status']),
            self.create_entry('npm', ['install']),
            self.create_entry('npm', ['run', 'dev']),
            self.create_entry('pip', ['install', 'django']),
        ]

        command_stats, _ = self.analyzer.analyze(entries)
        self.analyzer.command_stats = command_stats
        sorted_commands = self.analyzer.get_sorted_commands()

        self.assertEqual(sorted_commands[0][0], 'git')
        self.assertEqual(sorted_commands[1][0], 'npm')
        self.assertEqual(sorted_commands[2][0], 'pip')

    def test_arg_combos_count(self):
        """测试参数组合统计"""
        entries = [
            self.create_entry('npm', ['run', 'dev']),
            self.create_entry('npm', ['run', 'dev']),
            self.create_entry('npm', ['run', 'dev']),
            self.create_entry('npm', ['run', 'build']),
            self.create_entry('npm', ['run', 'build']),
            self.create_entry('npm', ['install']),
        ]

        command_stats, _ = self.analyzer.analyze(entries)

        npm_stats = command_stats['npm']
        self.assertIn('run dev', npm_stats.arg_combos)
        self.assertIn('run build', npm_stats.arg_combos)
        self.assertIn('install', npm_stats.arg_combos)
        self.assertEqual(npm_stats.arg_combos['run dev'], 3)
        self.assertEqual(npm_stats.arg_combos['run build'], 2)

    def test_preserve_arg_values(self):
        """测试保留参数具体值"""
        entries = [
            self.create_entry('curl', ['https://api.example.com/v1']),
            self.create_entry('curl', ['https://api.test.com/v2']),
            self.create_entry('curl', ['http://localhost:8080']),
        ]

        analyzer_without_preserve = CommandAnalyzer(preserve_arg_values=False)
        stats_without, _ = analyzer_without_preserve.analyze(entries)
        self.assertIn('<url>', list(stats_without['curl'].arg_combos.keys())[0])

        analyzer_with_preserve = CommandAnalyzer(preserve_arg_values=True)
        stats_with, _ = analyzer_with_preserve.analyze(entries)
        self.assertIn('https://api.example.com/v1', stats_with['curl'].arg_combos)
        self.assertIn('https://api.test.com/v2', stats_with['curl'].arg_combos)

    def test_path_replace_full(self):
        """测试路径全替换"""
        entries = [
            self.create_entry('cat', ['/home/user/docs/file.txt']),
            self.create_entry('cat', ['/tmp/other.log']),
        ]

        analyzer = CommandAnalyzer(path_replace_level=PathReplaceLevel.FULL)
        stats, _ = analyzer.analyze(entries)
        
        self.assertIn('<path>', stats['cat'].arg_combos)
        self.assertEqual(stats['cat'].arg_combos['<path>'], 2)

    def test_path_replace_basename(self):
        """测试路径保留文件名"""
        entries = [
            self.create_entry('cat', ['/home/user/docs/file.txt']),
            self.create_entry('cat', ['/tmp/other.log']),
        ]

        analyzer = CommandAnalyzer(path_replace_level=PathReplaceLevel.KEEP_BASENAME)
        stats, _ = analyzer.analyze(entries)
        
        self.assertIn('<path>/file.txt', stats['cat'].arg_combos)
        self.assertIn('<path>/other.log', stats['cat'].arg_combos)

    def test_path_replace_last_two(self):
        """测试路径保留最后两级"""
        entries = [
            self.create_entry('cat', ['/home/user/docs/file.txt']),
        ]

        analyzer = CommandAnalyzer(path_replace_level=PathReplaceLevel.KEEP_LAST_TWO)
        stats, _ = analyzer.analyze(entries)
        
        self.assertIn('<path>/docs/file.txt', stats['cat'].arg_combos)

    def test_path_replace_none(self):
        """测试路径不替换"""
        entries = [
            self.create_entry('cat', ['/home/user/docs/file.txt']),
        ]

        analyzer = CommandAnalyzer(path_replace_level=PathReplaceLevel.NONE)
        stats, _ = analyzer.analyze(entries)
        
        self.assertIn('/home/user/docs/file.txt', stats['cat'].arg_combos)

    def test_directory_stats(self):
        """测试目录统计"""
        entries = [
            self.create_entry('npm', ['run', 'dev'], directory='/home/user/project-web'),
            self.create_entry('npm', ['run', 'dev'], directory='/home/user/project-web'),
            self.create_entry('python', ['manage.py', 'runserver'], directory='/home/user/project-api'),
            self.create_entry('python', ['manage.py', 'migrate'], directory='/home/user/project-api'),
            self.create_entry('git', ['status'], directory='/home/user/project-web'),
        ]

        _, directory_stats = self.analyzer.analyze(entries)

        self.assertIn('/home/user/project-web', directory_stats)
        self.assertIn('/home/user/project-api', directory_stats)
        self.assertEqual(directory_stats['/home/user/project-web'].commands['npm'], 2)
        self.assertEqual(directory_stats['/home/user/project-web'].commands['git'], 1)
        self.assertEqual(directory_stats['/home/user/project-api'].commands['python'], 2)

    def test_complex_commands_marked(self):
        """测试复合命令（for、if、while等）标记为<complex command>"""
        entries = [
            self.create_entry('for', ['i', 'in', '1', '2', '3']),
            self.create_entry('if', ['[', '-f', 'file.txt', ']']),
            self.create_entry('while', ['true']),
            self.create_entry('case', ['$var', 'in']),
        ]

        command_stats, _ = self.analyzer.analyze(entries)

        self.assertEqual(command_stats['for'].count, 1)
        self.assertIn('<complex command>', command_stats['for'].arg_combos)
        self.assertEqual(command_stats['if'].count, 1)
        self.assertIn('<complex command>', command_stats['if'].arg_combos)
        self.assertEqual(command_stats['while'].count, 1)
        self.assertIn('<complex command>', command_stats['while'].arg_combos)
        self.assertEqual(command_stats['case'].count, 1)
        self.assertIn('<complex command>', command_stats['case'].arg_combos)


class TestDirectoryTracker(unittest.TestCase):
    """测试目录追踪器（简化版，只支持cd）"""

    def setUp(self):
        """设置测试环境"""
        self.tracker = DirectoryTracker()
        self.parser = HistoryParser()

    def create_entry(self, command: str, args: list = None) -> CommandEntry:
        """创建测试用的命令条目"""
        return CommandEntry(
            command=command,
            args=args or [],
            full_command=command + (' ' + ' '.join(args) if args else ''),
            directory=None
        )

    def test_basic_cd_tracking(self):
        """测试基础的cd追踪"""
        entries = [
            self.create_entry('cd', ['/home/user/project-web']),
            self.create_entry('npm', ['run', 'dev']),
            self.create_entry('cd', ['/home/user/project-api']),
            self.create_entry('python', ['manage.py', 'runserver']),
        ]

        processed = self.tracker.process_entries(entries)

        self.assertEqual(processed[0].directory, os.path.expanduser('~'))
        self.assertEqual(processed[1].directory, '/home/user/project-web')
        self.assertEqual(processed[2].directory, '/home/user/project-web')
        self.assertEqual(processed[3].directory, '/home/user/project-api')

    def test_cd_without_args(self):
        """测试不带参数的cd（返回home）"""
        entries = [
            self.create_entry('cd', ['/home/user/project-web']),
            self.create_entry('npm', ['install']),
            self.create_entry('cd', []),
            self.create_entry('git', ['status']),
        ]

        processed = self.tracker.process_entries(entries)

        self.assertEqual(processed[1].directory, '/home/user/project-web')
        self.assertEqual(processed[3].directory, os.path.expanduser('~'))

    def test_cd_dash(self):
        """测试 cd - 切换到上一个目录"""
        entries = [
            self.create_entry('cd', ['/home/user/project-web']),
            self.create_entry('npm', ['install']),
            self.create_entry('cd', ['/home/user/project-api']),
            self.create_entry('python', ['manage.py', 'runserver']),
            self.create_entry('cd', ['-']),
            self.create_entry('npm', ['run', 'build']),
        ]

        processed = self.tracker.process_entries(entries)

        self.assertEqual(processed[1].directory, '/home/user/project-web')
        self.assertEqual(processed[3].directory, '/home/user/project-api')
        self.assertEqual(processed[5].directory, '/home/user/project-web')

    def test_cd_dash_without_history_warns(self):
        """测试 cd - 没有历史时发出警告"""
        import warnings
        
        tracker = DirectoryTracker()
        entries = [
            self.create_entry('cd', ['-']),
        ]
        
        with warnings.catch_warnings(record=True) as w:
            warnings.simplefilter("always")
            tracker.process_entries(entries)
            
            self.assertEqual(len(w), 1)
            self.assertIn('没有上一个目录记录', str(w[0].message))

    def test_directory_mappings(self):
        """测试目录路径映射别名"""
        mappings = {
            '/home/user/very/long/path/to/project-web': '~/web',
            '/home/user/another/path/project-api': '~/api',
        }
        tracker_with_mappings = DirectoryTracker(mappings)
        
        entries = [
            self.create_entry('cd', ['/home/user/very/long/path/to/project-web']),
            self.create_entry('npm', ['run', 'dev']),
            self.create_entry('cd', ['/home/user/another/path/project-api']),
            self.create_entry('python', ['manage.py', 'runserver']),
        ]

        processed = tracker_with_mappings.process_entries(entries)

        self.assertEqual(processed[1].directory, '~/web')
        self.assertEqual(processed[3].directory, '~/api')

    def test_directory_mappings_subpath(self):
        """测试子路径的目录映射"""
        mappings = {
            '/home/user/work': '~/work',
        }
        tracker_with_mappings = DirectoryTracker(mappings)
        
        entries = [
            self.create_entry('cd', ['/home/user/work/projects/web']),
            self.create_entry('npm', ['run', 'dev']),
        ]

        processed = tracker_with_mappings.process_entries(entries)

        self.assertEqual(processed[1].directory, '~/work/projects/web')


class TestConfig(unittest.TestCase):
    """测试配置类"""

    def test_default_ignore_list(self):
        """测试默认忽略列表"""
        config = Config()
        
        for cmd in DEFAULT_IGNORE_COMMANDS:
            self.assertIn(cmd, config.ignore_commands, f"{cmd} 应该在默认忽略列表中")

    def test_custom_ignore_list_from_file(self):
        """测试从文件加载自定义忽略列表"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False) as f:
            json_content = '''{
                "ignore_commands": ["custom_cmd", "test_cmd", "debug"]
            }'''
            f.write(json_content)
            temp_path = f.name

        try:
            config = Config.from_file(temp_path)
            self.assertEqual(config.ignore_commands, ["custom_cmd", "test_cmd", "debug"])
        finally:
            os.unlink(temp_path)

    def test_directory_mappings_from_file(self):
        """测试从文件加载目录映射"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False) as f:
            json_content = '''{
                "ignore_commands": ["cd", "ls"],
                "directory_mappings": {
                    "/home/user/long/path": "~/short",
                    "/home/user/another": "~/other"
                }
            }'''
            f.write(json_content)
            temp_path = f.name

        try:
            config = Config.from_file(temp_path)
            self.assertEqual(config.ignore_commands, ["cd", "ls"])
            self.assertEqual(config.directory_mappings['/home/user/long/path'], '~/short')
            self.assertEqual(config.directory_mappings['/home/user/another'], '~/other')
        finally:
            os.unlink(temp_path)

    def test_save_config(self):
        """测试保存配置"""
        with tempfile.NamedTemporaryFile(suffix='.json', delete=False) as f:
            temp_path = f.name

        try:
            config = Config()
            config.ignore_commands = ['cmd1', 'cmd2']
            config.directory_mappings = {'/old/path': '/new/path'}
            config.save(temp_path)

            loaded = Config.from_file(temp_path)
            self.assertEqual(loaded.ignore_commands, ['cmd1', 'cmd2'])
            self.assertEqual(loaded.directory_mappings, {'/old/path': '/new/path'})
        finally:
            os.unlink(temp_path)


class TestDetectionFunctions(unittest.TestCase):
    """测试检测函数"""

    def test_detect_shell_type_by_filename(self):
        """测试根据文件名检测Shell类型"""
        test_cases = [
            ('/home/user/.bash_history', 'bash'),
            ('/home/user/.zsh_history', 'zsh'),
            ('/home/user/.config/fish/fish_history', 'fish'),
            ('history.txt', None),
            ('.history', 'bash'),
        ]

        for filepath, expected in test_cases:
            with self.subTest(filepath=filepath):
                result = detect_shell_type_by_filename(filepath)
                self.assertEqual(result, expected)

    def test_detect_output_format(self):
        """测试根据文件后缀检测输出格式"""
        test_cases = [
            ('output.md', 'markdown'),
            ('output.markdown', 'markdown'),
            ('output.html', 'html'),
            ('output.htm', 'html'),
            ('output.txt', None),
            (None, None),
            ('', None),
        ]

        for filepath, expected in test_cases:
            with self.subTest(filepath=filepath):
                result = detect_output_format(filepath)
                self.assertEqual(result, expected)


class TestIntegrationWithSampleData(unittest.TestCase):
    """使用构造的样本数据进行集成测试"""

    @classmethod
    def setUpClass(cls):
        """加载测试样本数据"""
        sample_path = os.path.join(os.path.dirname(__file__), 'test_history_sample.txt')
        with open(sample_path, 'r', encoding='utf-8') as f:
            cls.sample_content = f.read()

    def setUp(self):
        """设置测试环境"""
        self.parser = HistoryParser()
        self.ignore_patterns = ['cd', 'ls', 'pwd', 'echo', 'exit', 'clear', 'history', 'dirs']
        self.analyzer = CommandAnalyzer()
        self.tracker = DirectoryTracker()

    def _filter_entries(self, entries):
        """过滤掉应该忽略的命令"""
        return filter_entries(entries, self.ignore_patterns)

    def test_full_workflow(self):
        """测试完整工作流"""
        entries = self.parser.parse(self.sample_content, 'bash')
        self.assertGreater(len(entries), 0, "应该解析出至少一条命令")

        entries_with_dir = self.tracker.process_entries(entries)
        filtered_entries = self._filter_entries(entries_with_dir)

        command_stats, directory_stats = self.analyzer.analyze(filtered_entries)
        self.assertGreater(len(command_stats), 0, "应该统计出至少一个命令")

    def test_expected_command_frequencies(self):
        """验证预期的命令频率"""
        entries = self.parser.parse(self.sample_content, 'bash')
        entries_with_dir = self.tracker.process_entries(entries)
        filtered_entries = self._filter_entries(entries_with_dir)
        command_stats, _ = self.analyzer.analyze(filtered_entries)

        print(f"\n命令统计结果:")
        for cmd, stats in sorted(command_stats.items(), key=lambda x: x[1].count, reverse=True):
            print(f"  {cmd}: {stats.count} 次")

        sorted_cmds = sorted(command_stats.items(), key=lambda x: x[1].count, reverse=True)

        top_cmd = sorted_cmds[0][0]
        self.assertIn(top_cmd, ['git', 'npm', 'python', 'docker'],
                      f"高频命令应该是git、npm、python或docker中的一个，实际是: {top_cmd}")

        for cmd in ['git', 'npm', 'python', 'docker']:
            if cmd in command_stats:
                self.assertGreater(command_stats[cmd].count, 0, f"{cmd} 应该有统计记录")

    def test_directory_grouping(self):
        """验证目录分组"""
        entries = self.parser.parse(self.sample_content, 'bash')
        entries_with_dir = self.tracker.process_entries(entries)
        filtered_entries = self._filter_entries(entries_with_dir)
        _, directory_stats = self.analyzer.analyze(filtered_entries)

        print(f"\n目录统计结果:")
        for dir_name, stats in sorted(directory_stats.items(), 
                                        key=lambda x: sum(x[1].commands.values()), reverse=True):
            total = sum(stats.commands.values())
            print(f"  {dir_name}: {total} 条命令")

        expected_dirs = ['/home/user/project-web', '/home/user/project-api', '/home/user']
        found_dirs = []
        
        for dir_name in directory_stats.keys():
            for expected in expected_dirs:
                if expected in dir_name or dir_name.endswith(expected.split('/')[-1]):
                    found_dirs.append(dir_name)
                    break

        print(f"\n找到的相关目录: {found_dirs}")
        self.assertGreater(len(found_dirs), 0, "应该找到至少一个预期的目录")

    def test_arg_combos_for_npm(self):
        """验证npm的参数组合"""
        entries = self.parser.parse(self.sample_content, 'bash')
        entries_with_dir = self.tracker.process_entries(entries)
        filtered_entries = self._filter_entries(entries_with_dir)
        command_stats, _ = self.analyzer.analyze(filtered_entries)

        if 'npm' in command_stats:
            npm_stats = command_stats['npm']
            print(f"\nnpm 参数组合:")
            for arg, count in npm_stats.arg_combos.items():
                print(f"  {arg}: {count} 次")

            expected_args = ['run dev', 'run build', 'install', 'run test']
            found_args = []
            for expected in expected_args:
                for arg in npm_stats.arg_combos.keys():
                    if expected in arg:
                        found_args.append(expected)
                        break
            
            print(f"\n找到的npm参数: {found_args}")
            self.assertGreater(len(found_args), 0, "应该找到至少一个预期的npm参数组合")

    def test_output_generator(self):
        """测试输出生成器"""
        entries = self.parser.parse(self.sample_content, 'bash')
        entries_with_dir = self.tracker.process_entries(entries)
        filtered_entries = self._filter_entries(entries_with_dir)
        command_stats, directory_stats = self.analyzer.analyze(filtered_entries)

        output_gen = OutputGenerator(command_limit=10, arg_limit=3)

        markdown = output_gen.generate_markdown(
            command_stats, directory_stats, "测试命令速查表"
        )

        self.assertIn('# 测试命令速查表', markdown, "Markdown应该包含标题")
        self.assertIn('## 高频命令统计', markdown, "Markdown应该包含高频命令统计")
        self.assertIn('| 排名 | 命令 | 使用次数 | 常用参数组合 |', markdown, 
                      "Markdown应该包含表格头")

        html = output_gen.generate_html(
            command_stats, directory_stats, "测试命令速查表"
        )

        self.assertIn('<title>测试命令速查表</title>', html, "HTML应该包含标题")
        self.assertIn('<h2>高频命令统计</h2>', html, "HTML应该包含高频命令统计")
        self.assertIn('<table>', html, "HTML应该包含表格")


def run_tests():
    """运行所有测试"""
    print("=" * 60)
    print("命令行速查表工具测试")
    print("=" * 60)

    loader = unittest.TestLoader()
    suite = unittest.TestSuite()

    suite.addTests(loader.loadTestsFromTestCase(TestHistoryParser))
    suite.addTests(loader.loadTestsFromTestCase(TestCommandAnalyzer))
    suite.addTests(loader.loadTestsFromTestCase(TestDirectoryTracker))
    suite.addTests(loader.loadTestsFromTestCase(TestConfig))
    suite.addTests(loader.loadTestsFromTestCase(TestDetectionFunctions))
    suite.addTests(loader.loadTestsFromTestCase(TestIntegrationWithSampleData))

    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)

    print("\n" + "=" * 60)
    if result.wasSuccessful():
        print("所有测试通过！")
    else:
        print(f"测试失败: {len(result.failures)} 个失败, {len(result.errors)} 个错误")
    print("=" * 60)

    return result.wasSuccessful()


if __name__ == '__main__':
    success = run_tests()
    sys.exit(0 if success else 1)
