"""Group known workpiece-library controls from pre-1.19 tasks, without
deleting legacy records or authorizing any action from historical evidence."""
from collections import defaultdict
from hashlib import sha256

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from system_settings.models import AutomationElement, AutomationTask
from system_settings.page_library import PageMap, application_key, control_key, digest, save_pages


def label(text):
    return sha256(text.encode()).hexdigest()


CAPTIONS = {label(raw): name for raw, name in [
    ('工件库管理 v', '工件库管理'), ('工件库管理', '工件库管理'),
    ('新增工件库', '新增工件库'), ('编辑当前工件库', '编辑当前工件库'),
    ('请输入工件库名称', '工件库名称'), ('请输入操作员', '操作员'),
    ('可填写适用工位、焊缝类型或班组说明', '备注信息'), ('取消', '取消'), ('确定', '确定'),
]}


def reconstruct(task):
    path = (task.windows_launch or {}).get('path')
    if not path or not task.started_at or not task.finished_at:
        raise CommandError('需要指定已结束且已绑定 Windows 客户端的任务。')
    app = application_key(path)
    cases = {c['id']: c for c in task.cases}
    passed = {(event.case_id, event.step) for event in task.events.filter(outcome='passed', has_screenshot=True)}
    items = AutomationElement.objects.filter(project_id=task.project_id, version_id=task.version_id,
        node_id=task.node_id, page__isnull=True, learned_case_id__in=cases, updated_at__range=(task.started_at, task.finished_at))
    groups = defaultdict(list)
    for item in items:
        if not item.learned_step or not item.locator.get('control') or not item.enabled:
            continue
        c = cases[item.learned_case_id]
        steps = c.get('actions') or c.get('steps', '').splitlines()
        n = item.learned_step
        if n <= len(steps) and (c['id'], f'步骤 {n} · {steps[n-1]}'[:120].rstrip()) in passed:
            groups[c['id']].append(item)
    pages = defaultdict(dict)
    rows = {}
    for cid, items in groups.items():
        module = cases[cid]['module']
        current = None

        def page(name, parent=None, via=None):
            key = digest([app, module, name])
            links = [dict(parent=parent['key'], via=via)] if parent else []
            return pages[module].setdefault(name, dict(key=key, name=name, status='pending', entries=links, controls=[]))

        for item in sorted(items, key=lambda i: (i.learned_step, i.locator.get('position', 0))):
            control = item.locator['control'].copy()
            name = CAPTIONS.get(control.get('label'))
            step = (cases[cid].get('actions') or cases[cid]['steps'].splitlines())[item.learned_step - 1]
            if not name and control['role'] == 'Button' and '展开工件库列表' in step and '下拉' not in item.name:
                name = '当前工件库下拉框'
                control['label'] = label(name)
            if not name:
                continue
            if name in ('工件库管理', '当前工件库下拉框'):
                current = page('主界面')
            elif name in ('新增工件库', '编辑当前工件库'):
                current = page('工件库管理', page('主界面'), '工件库管理')
            elif not current or current['name'] not in ('新建工件库', '编辑工件库'):
                continue
            key = control_key(current['key'], control)
            if key not in rows:
                row = dict(name=name, control=control, operations=[], position=item.locator.get('position', 1))
                current['controls'].append(row)
                rows[key] = row
            if item.kind not in rows[key]['operations']:
                rows[key]['operations'].append(item.kind)
            if name in ('新增工件库', '编辑当前工件库'):
                current = page('新建工件库' if name == '新增工件库' else '编辑工件库', current, name)
            elif name in ('取消', '确定'):
                current = None
    for module, nodes in pages.items():
        data = PageMap(data=dict(app=app, nodes=list(nodes.values())))
        data.is_valid(raise_exception=True)
        yield module, data.validated_data


class Command(BaseCommand):
    help = '从已完成的工件库测试提取待验证的页面和控件。默认只预览。'

    def add_arguments(self, parser):
        parser.add_argument('task', type=int)
        parser.add_argument('--apply', action='store_true')

    @transaction.atomic
    def handle(self, task, apply, **options):
        item = AutomationTask.objects.get(pk=task)
        for module, data in reconstruct(item):
            for node in data['nodes']:
                self.stdout.write(f"{module} / {node['name']}  " + '、'.join(r['name'] for r in node['controls']))
            if apply:
                save_pages(item, module, data, origin='history')
