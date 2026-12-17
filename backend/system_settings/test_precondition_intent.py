import yaml
from django.test import SimpleTestCase

from .midscene_yaml import build_yaml
from .skill_rules import DEFAULT_PREPARATION, apply_preparation


class PreconditionIntentTests(SimpleTestCase):
    def before(self, condition, *, title='查看本月订单', module='订单查询', **settings):
        case = dict(
            id=81, title=title, module=module, test_item='筛选', preconditions=condition,
            skills=[{'kind': 'module', 'body': '仅供运行时使用'}],
            policy={'verification': 'final', 'ready_condition': ['已打开应用']},
            actions=['点击查询'], expected='显示结果', test_data='备注：仅用作输入',
        )
        apply_preparation(case, DEFAULT_PREPARATION | settings)
        before = yaml.safe_load(build_yaml(case))['beforeEach']
        self.assertEqual(before[0], {'aiAssert': '已打开应用'})
        self.assertEqual([s['aiAssert'] for s in before[1:] if 'aiAssert' in s], condition.splitlines())
        return before[1:]

    def test_navigation_uses_case_context_without_project_specific_commands(self):
        for title, module, goal in [
            ('查看本月订单', '订单查询', '已进入订单中心'),
            ('查看同步时间', '账户中心', '连接记录页面已打开'),
            ('查看曲线', '采集报表', '传感器历史报表页面可见'),
            ('找回密码', '身份认证', '登录页面已显示'),
            ('Review invoices', 'Billing', 'The invoice tab is visible'),
        ]:
            with self.subTest(goal=goal):
                action, check = self.before(goal, title=title, module=module)
                prompt = action['aiAct']
                for value in (title, module, '筛选', goal, 'Skill', '当前画面', '正式步骤', '测试数据'):
                    self.assertIn(value, prompt)
                for value in ('仅供运行时使用', '仅用作输入', '工件库', '激光', '搜索传感器'):
                    self.assertNotIn(value, prompt)
                self.assertEqual(check, {'aiAssert': goal})

    def test_account_data_and_device_goals_use_original_text_and_assertions(self):
        for goal in [
            '用户已登录', '当前用户为管理员', '切换账号', '用户已注销', '输入密码和验证码',
            '已创建订单', '已新建工件库', '已删除工件库', '已修改记录', '已保存设置', '已提交申请',
            '已导入文件', '已覆盖数据', '已支付', '测试账户已付款', '当前订单状态为已付款', '已下单', '已发送消息',
            '数据库已连接', '网关已断开', '重启设备并打开页面', '登录并进入订单页面',
            '登录页面已打开，用户已登录', '传感器已断开', '传感器已重连', '重新连接传感器',
            '切换传感器', '开启激光', '激光已关闭', '设备已重启', '设备已关机', '设备已通电', '设备已断电',
        ]:
            with self.subTest(goal=goal):
                action, check = self.before(goal, list_mode='off')
                self.assertIn(goal, action['aiAct'])
                self.assertNotRegex(action['aiAct'], '不得登录|仅做必要|目标不唯一|不得.*操作设备')
                self.assertEqual(check, {'aiAssert': goal})

    def test_list_modes_and_missing_or_duplicate_records(self):
        condition = '客户列表中不存在“客户甲”'
        show, check, close = self.before(condition, list_mode='read')
        self.assertIn('只读展示', show['aiAct'])
        self.assertNotIn('客户甲', show['aiAct'])
        self.assertIn('保持当前选项', close['aiAct'])
        self.assertEqual(self.before(condition, list_mode='off'), [check])
        for selected in ['客户列表已选中“客户乙”', '当前工件库为“样件A”', '工件库列表中已选中同名的第二条记录']:
            choose, verify = self.before(selected, allow_test_data=False)
            self.assertIn(selected, choose['aiAct'])
            self.assertIn('同名', choose['aiAct'])
            self.assertIn('创建', choose['aiAct'])
            self.assertNotRegex(choose['aiAct'], '唯一已有|不新建|目标不唯一')
            self.assertEqual(self.before(selected, list_mode='read'), [verify])
            self.assertEqual(self.before(selected, list_mode='off'), [verify])
        self.assertIn('aiAct', self.before('已创建所需工件库', list_mode='off')[0])

    def test_sensor_gate_does_not_cancel_other_operations(self):
        action, check = self.before('用户已登录，传感器已连接，激光已关闭')
        self.assertIn('用户已登录', action['aiAct'])
        self.assertIn('激光已关闭', action['aiAct'])
        self.assertNotIn('传感器已连接', action['aiAct'])
        self.assertEqual(check, {'aiAssert': '用户已登录，传感器已连接，激光已关闭'})
        for line in ['搜索传感器', '传感器已连接', 'Sensor connected']:
            self.assertEqual(self.before(line), [{'aiAssert': line}])

    def test_switch_off_and_original_assertion_order(self):
        goals = ['用户已登录', '订单查询页面已显示', '客户列表已选中“乙”']
        checks = [{'aiAssert': goal} for goal in goals]
        self.assertEqual(self.before('\n'.join(goals), enabled=False), checks)
        self.assertEqual([next(iter(s)) for s in self.before('\n'.join(goals))],
                         ['aiAct', 'aiAssert'] * len(goals))
