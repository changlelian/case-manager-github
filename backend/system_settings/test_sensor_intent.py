from django.test import SimpleTestCase
import yaml

from .midscene_yaml import build_yaml
from .skill_rules import DEFAULT_PREPARATION, apply_preparation


class SensorIntentTests(SimpleTestCase):
    def prepare(self, **changes):
        case = dict(
            id=40191, title='查看当前工件库', module='新建工件库', preconditions='传感器已连接',
            actions=['展开工件库列表'], expected='显示当前工件库',
            policy={'verification': 'final'},
            skills=[{'kind': 'overview', 'rules': {'prepare_sensor': True}}],
        ) | changes
        apply_preparation(case, DEFAULT_PREPARATION)
        return case['policy']['preparation'], yaml.safe_load(build_yaml(case))['beforeEach']

    def test_read_only_observations_keep_the_connection_goal(self):
        for change in [
            {'title': '检查传感器连接状态是否保持'},
            {'actions': ['确认目标真实传感器已连接，并确认右侧显示 JOB 卡片列表']},
            {'actions': ['记录操作前页面可见值、列表数量、当前选择以及相关连接/运行状态']},
            {'expected': '左侧功能栏可见“搜索传感器、激光开/关、图像保存、工件库”'},
            {'expected': '“搜索传感器”按钮可见，顶部“传感器通讯”显示已连接'},
            {'expected': '已逐项记录目标传感器型号/设备标识/IP/连接状态'},
            {'expected': '传感器连接、机器人连接、激光和状态码与操作前基线相同'},
            {'expected': '传感器连接保持不变'},
        ]:
            with self.subTest(change=change):
                preparation, before = self.prepare(**change)
                self.assertEqual(preparation['skill_scope'], {})
                self.assertIn('aiAct', before[0])
                self.assertEqual(before[1:], [{'aiAssert': '传感器已连接'}])

    def test_reviewed_text_does_not_revoke_skill_scope(self):
        for change in [
            {'title': '验证搜索传感器功能'}, {'module': '传感器连接测试'}, {'test_item': '切换传感器'},
            {'actions': ['点击“搜索传感器”按钮并确认列表可见']},
            {'actions': ['查看传感器连接状态，点击连接传感器']},
            {'actions': ['确认已连接后断开，再重新连接']},
            {'actions': ['选择目标设备后连接']},
            {'actions': ['记录连接状态', '切换至另一台传感器']},
            {'expected': '弹出搜索传感器对话框'}, {'expected': '出现连接成功提示'},
            {'expected': '已连接后模拟掉线，验证自动重连'},
            {'expected': '顶部显示已连接；点击搜索传感器后设备列表可见'},
            {'expected': '传感器连接状态由未连接变为已连接'},
            {'expected': '传感器连接'},
        ]:
            with self.subTest(change=change):
                preparation, before = self.prepare(**change)
                self.assertEqual(preparation['skill_scope'], {})
                self.assertIn('若操作本身是待测步骤，只核对状态', before[0]['aiAct'])
                self.assertEqual(before[1], {'aiAssert': '传感器已连接'})

    def test_never_infer_permission_from_observations(self):
        for change in [
            {'skills': []}, {'skills': [{'kind': 'overview', 'rules': {'prepare_sensor': False}}]},

        ]:
            with self.subTest(change=change):
                preparation, before = self.prepare(expected='传感器连接状态不变', **change)
                self.assertNotIn('sensor', preparation)
                self.assertTrue(all('aiAssert' in row for row in before))

    def test_generic_skill_scope_uses_original_conditions_and_optional_target(self):
        rules = {'preparation_mode': 'skill', 'reuse_sensor_ip': '192.0.2.9'}
        goal = '工控机 IP 为 192.0.2.9，右侧按钮显示断开连接'
        prep, before = self.prepare(skills=[dict(kind='overview', rules=rules)], preconditions=goal)
        self.assertEqual(prep['skill_scope'], {'ip': '192.0.2.9'})
        self.assertIn(goal, before[0]['aiAct'])
        self.assertIn('唯一匹配 IP 192.0.2.9', before[0]['aiAct'])
        self.assertNotIn('传感器', before[0]['aiAct'])
        self.assertEqual(before[1], {'aiAssert': goal})

    def test_check_only_overview_never_generates_actions(self):
        case = dict(id=1, title='检查', preconditions='登录系统', actions=['检查首页'], expected='成功',
                    policy={'verification': 'final'},
                    skills=[dict(kind='overview', rules={'preparation_mode': 'check'})])
        apply_preparation(case, DEFAULT_PREPARATION)
        self.assertNotIn('preparation', case['policy'])
        self.assertEqual(yaml.safe_load(build_yaml(case))['beforeEach'], [{'aiAssert': '登录系统'}])

    def test_connection_and_state_changes_are_independent_goals(self):
        preparation, before = self.prepare(preconditions='传感器已连接\n传感器保持断开')
        self.assertEqual(preparation['skill_scope'], {})
        self.assertEqual([next(iter(s)) for s in before], ['aiAct', 'aiAssert'] * 2)
        self.assertIn('传感器保持断开', before[2]['aiAct'])
        for goal in ['传感器未连接', '传感器已断开', '切换到传感器B', '重新连接传感器', '传感器重连成功']:
            preparation, before = self.prepare(preconditions=goal, skills=[])
            self.assertNotIn('sensor_check_reason', preparation)
            self.assertIn(goal, before[0]['aiAct'])
            self.assertEqual(before[1:], [{'aiAssert': goal}])

    def test_original_multiline_goals_survive_without_a_phrase_match(self):
        goals = ['1、激光跟踪软件启动并且连接传感器，关闭激光', '2、确认探头已联机', '3、检查传感器是否已连接']
        policy, before = self.prepare(preconditions='\n'.join(goals))
        self.assertNotIn('sensor_check_reason', policy)
        self.assertEqual(len(before), 6)
        for i, goal in enumerate(goals):
            self.assertIn('准备前置条件「' + goal + '」', before[i * 2]['aiAct'])
            self.assertNotIn('留给断言核对', before[i * 2]['aiAct'])
            self.assertEqual(before[i * 2 + 1], {'aiAssert': goal})

    def test_authorized_goal_keeps_original_assertion(self):
        for goal in ['1、激光跟踪软件已经启动，传感器已连接', '已连接一台真实传感器',
                     '测试传感器连接成功', '传感器通讯显示“已连接”']:
            with self.subTest(goal=goal):
                preparation, before = self.prepare(preconditions=goal)
                self.assertEqual(preparation['skill_scope'], {})
                self.assertIn('查看当前工件库', before[0]['aiAct'])
                self.assertNotRegex(before[0]['aiAct'], '不切换|不重连|不操作激光')
                self.assertIn('应用 Skill 明确授权', before[0]['aiAct'])
                self.assertEqual(before[1:], [{'aiAssert': goal}])
