from django.db import models

from projects.models import Version

class SystemSetting(models.Model):
    key = models.CharField(max_length=50, unique=True)
    value = models.TextField(blank=True, default='')
    description = models.CharField(max_length=200, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.key}: {self.value}"


class ExecutionNode(models.Model):
    # Legacy nodes and nodes whose creator was removed remain admin-only.
    created_by = models.ForeignKey('accounts.User', on_delete=models.SET_NULL, null=True,
                                   related_name='+', editable=False)

    class Location(models.TextChoices):
        WORKSTATION = 'workstation', '本机工作站'
        SERVER = 'server', '服务器'

    class Platform(models.TextChoices):
        WINDOWS = 'windows', 'Windows'
        LINUX = 'linux', 'Linux'
        ANDROID = 'android', 'Android'

    class Environment(models.TextChoices):
        SIMULATOR = 'simulator', '模拟器'
        HARDWARE = 'hardware', '实机'

    name = models.CharField(max_length=100, unique=True)
    location = models.CharField(max_length=16, choices=Location.choices)
    platform = models.CharField(max_length=12, choices=Platform.choices)
    windows_project = models.ForeignKey('projects.Project', on_delete=models.SET_NULL, null=True, blank=True,
                                        related_name='+')
    script_enabled = models.BooleanField(default=False)
    script_error = models.CharField(max_length=240, blank=True, default='')
    script_commit = models.CharField(max_length=40, blank=True, default="")
    windows_launch = models.JSONField(null=True, blank=True)
    android_project = models.ForeignKey('projects.Project', on_delete=models.SET_NULL, null=True, blank=True)
    android_serial = models.CharField(max_length=128, unique=True, null=True, blank=True)
    android_package = models.CharField(max_length=255, blank=True, default='')
    environments = models.JSONField(default=list)
    description = models.CharField(max_length=255, blank=True, default='')
    is_enabled = models.BooleanField(default=True)
    credential_hash = models.CharField(max_length=64, unique=True, editable=False)
    hostname = models.CharField(max_length=128, blank=True, default='')
    agent_version = models.CharField(max_length=50, blank=True, default='')
    last_seen_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-id']

    def __str__(self):
        return self.name

    @property
    def android_target(self):
        if self.platform != self.Platform.ANDROID:
            return None
        return {'serial': self.android_serial, 'package': self.android_package, 'project': self.android_project_id}


class ExecutionNodeAccess(models.Model):
    """A short-lived, single-use launch ticket, replaced on redemption by a runner session."""
    node = models.ForeignKey(ExecutionNode, on_delete=models.CASCADE, related_name='command_access')
    token_hash = models.CharField(max_length=64, unique=True, editable=False)
    expires_at = models.DateTimeField(db_index=True)


class ApplicationSkill(models.Model):
    class Kind(models.TextChoices):
        PLATFORM = 'platform', '平台执行规则'
        OVERVIEW = 'overview', '应用概览'
        MODULE = 'module', '模块技能'

    project = models.ForeignKey('projects.Project', on_delete=models.CASCADE, related_name='application_skills',
                                null=True, blank=True)
    library = models.CharField(max_length=20, choices=Version.Category.choices, blank=True, default='')
    name = models.CharField(max_length=80)
    kind = models.CharField(max_length=12, choices=Kind.choices)
    module = models.CharField(max_length=128, blank=True, default='')
    software_version = models.CharField(max_length=64, blank=True, default='')
    body = models.TextField(max_length=12000)
    rules = models.JSONField(default=dict, blank=True)
    has_draft = models.BooleanField(default=True)
    revisions = models.JSONField(default=list, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['kind', 'name', 'id']
        constraints = [
            models.CheckConstraint(
                condition=(models.Q(kind='platform', project__isnull=True, library='', software_version='', module='')
                           | models.Q(kind__in=['overview', 'module'], project__isnull=False)),
                name='application_skill_scope',
            ),
        ]

    def __str__(self):
        return self.name


class FailureStrategy(models.TextChoices):
    CONTINUE = 'continue', '保留当前环境'
    RESTART = 'restart', '重启软件后继续'
    RETRY = 'retry', '重启后重试本条'
    STOP = 'stop', '停止执行任务'


class AutomationPlan(models.Model):
    project = models.ForeignKey('projects.Project', on_delete=models.CASCADE)
    version = models.ForeignKey('projects.Version', on_delete=models.SET_NULL, null=True)
    name = models.CharField(max_length=120)
    failure_strategy = models.CharField(max_length=12, choices=FailureStrategy.choices, default=FailureStrategy.CONTINUE)
    revision = models.PositiveIntegerField(default=1)
    created_by = models.ForeignKey('accounts.User', on_delete=models.SET_NULL, null=True, related_name='+')
    approved_by = models.ForeignKey('accounts.User', on_delete=models.SET_NULL, null=True, related_name='+')
    approved_at = models.DateTimeField(null=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-updated_at', '-id']


class AutomationPlanCase(models.Model):
    plan = models.ForeignKey(AutomationPlan, on_delete=models.CASCADE, related_name='items')
    # Retain the reference when the source is removed so the plan needs review.
    case_id = models.PositiveBigIntegerField()
    title = models.TextField()
    module = models.CharField(max_length=128, blank=True)
    fingerprint = models.CharField(max_length=64, blank=True)
    method = models.CharField(max_length=12, blank=True)
    steps = models.JSONField(default=list)
    verification = models.CharField(max_length=8, default='final')
    test_data = models.TextField(blank=True)
    risks = models.JSONField(default=list)

    class Meta:
        ordering = ['id']
        constraints = [models.UniqueConstraint(fields=['plan', 'case_id'], name='automation_plan_case_unique')]


class AutomationTask(models.Model):
    class Status(models.TextChoices):
        QUEUED = 'queued', '排队中'
        RUNNING = 'running', '执行中'
        CANCELLING = 'cancelling', '停止中'
        COMPLETED = 'completed', '已完成'
        CANCELLED = 'cancelled', '已取消'
        INTERRUPTED = 'interrupted', '已中断'

    project = models.ForeignKey('projects.Project', on_delete=models.CASCADE)
    version = models.ForeignKey('projects.Version', on_delete=models.SET_NULL, null=True)
    plan = models.ForeignKey(AutomationPlan, on_delete=models.SET_NULL, null=True, blank=True)
    plan_name = models.CharField(max_length=120, blank=True, default='')
    plan_revision = models.PositiveIntegerField(null=True, blank=True)
    failure_strategy = models.CharField(max_length=12, choices=FailureStrategy.choices, default=FailureStrategy.CONTINUE)
    node = models.ForeignKey(ExecutionNode, on_delete=models.SET_NULL, null=True)
    device = models.ForeignKey('projects.ProjectTestDevice', on_delete=models.SET_NULL, null=True, blank=True)
    created_by = models.ForeignKey('accounts.User', on_delete=models.SET_NULL, null=True)
    name = models.CharField(max_length=120)
    version_name = models.CharField(max_length=64)
    vision_model = models.JSONField(null=True, blank=True)
    node_name = models.CharField(max_length=100)
    windows_launch = models.JSONField(null=True, blank=True)
    android_target = models.JSONField(null=True, blank=True)
    device_name = models.CharField(max_length=128, blank=True, default='')
    cases = models.JSONField()
    explorations = models.JSONField(default=list, blank=True)
    case_count = models.PositiveSmallIntegerField()
    current_case_id = models.PositiveBigIntegerField(null=True, blank=True)
    stop_case_requested = models.BooleanField(default=False)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.QUEUED)
    lease = models.CharField(max_length=48, blank=True, default='')
    lease_until = models.DateTimeField(null=True, blank=True)
    message = models.CharField(max_length=500, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    # Event-backed replays have no dump to remove. Hide the report without losing its log.
    report_deleted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-id']
        indexes = [models.Index(fields=['node', 'status'], name='automation_node_status_idx')]
        constraints = [models.UniqueConstraint(
            fields=['node'], condition=models.Q(status__in=['running', 'cancelling']),
            name='automation_one_active_task_per_node',
        )]


class AutomationCaseReport(models.Model):
    """One compressed Midscene dump per case in a run. Zero denotes setup only."""
    task = models.ForeignKey(AutomationTask, on_delete=models.CASCADE, related_name='case_reports')
    case_id = models.PositiveBigIntegerField()
    dump_gzip = models.BinaryField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['task', 'case_id'], name='automation_case_report_unique'),
        ]


class AutomationEvent(models.Model):
    class Outcome(models.TextChoices):
        PASSED = 'passed', '通过'
        FAILED = 'failed', '断言失败'
        UNCERTAIN = 'uncertain', '无法确认'
        BLOCKED = 'blocked', '阻塞'
        ERROR = 'error', '执行异常'
        STOPPED = 'stopped', '已停止'

    task = models.ForeignKey(AutomationTask, on_delete=models.CASCADE, related_name='events')
    sequence = models.PositiveIntegerField()
    case_id = models.PositiveBigIntegerField(null=True)
    exploration = models.PositiveSmallIntegerField(null=True, blank=True)
    step = models.CharField(max_length=120)
    outcome = models.CharField(max_length=12, choices=Outcome.choices)
    is_result = models.BooleanField(default=False)
    expected = models.TextField(blank=True, default='')
    actual = models.TextField(blank=True, default='')
    rule_issues = models.JSONField(null=True, blank=True)
    screenshot = models.BinaryField(blank=True, default=bytes)
    has_screenshot = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['sequence']
        constraints = [
            models.UniqueConstraint(fields=['task', 'sequence'], name='automation_event_sequence_unique'),
            models.UniqueConstraint(fields=['task', 'case_id'], condition=models.Q(is_result=True),
                                    name='automation_one_result_per_case'),
        ]


# Retain the two legacy tables and their foreign keys for existing installations.
# Execution no longer reads or updates the stored pages and locators.
class AutomationPage(models.Model):
    STATES = [('new', '新发现'), ('pending', '待验证'), ('verified', '已验证'),
              ('conflict', '存在冲突'), ('invalid', '已失效')]
    project = models.ForeignKey('projects.Project', on_delete=models.CASCADE)
    version = models.ForeignKey('projects.Version', on_delete=models.CASCADE)
    node = models.ForeignKey(ExecutionNode, on_delete=models.CASCADE)
    module = models.CharField(max_length=128, blank=True)
    app = models.CharField(max_length=64)
    key = models.CharField(max_length=64)
    name = models.CharField(max_length=80)
    parent = models.ForeignKey('self', on_delete=models.SET_NULL, null=True, related_name='children')
    entrances = models.JSONField(default=list)
    status = models.CharField(max_length=10, choices=STATES, default='new')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['project', 'version', 'node', 'module', 'app', 'key'],
                                    name='automation_page_scope'),
        ]


class AutomationElement(models.Model):
    """A node-local locator or observed action. No input values or screenshots."""
    KINDS = [('tap', '点击'), ('input', '输入'), ('double', '双击'), ('right', '右击'),
             ('hover', '悬停'), ('scroll', '滚动'), ('clear', '清空输入'), ('key', '按键'),
             ('swipe', '滑动'), ('other', '其他操作')]
    project = models.ForeignKey('projects.Project', on_delete=models.CASCADE)
    version = models.ForeignKey('projects.Version', on_delete=models.CASCADE)
    node = models.ForeignKey(ExecutionNode, on_delete=models.CASCADE)
    module = models.CharField(max_length=128, blank=True)
    key = models.CharField(max_length=64)
    name = models.CharField(max_length=100)
    kind = models.CharField(max_length=8, choices=KINDS)
    locator = models.JSONField(default=dict)
    page = models.ForeignKey(AutomationPage, on_delete=models.CASCADE, null=True, related_name='controls')
    operations = models.JSONField(default=list)
    status = models.CharField(max_length=10, choices=AutomationPage.STATES, default='pending')
    context = models.CharField(max_length=64, blank=True, default='')
    learned_case_id = models.PositiveBigIntegerField(null=True, blank=True)
    learned_step = models.PositiveSmallIntegerField(null=True, blank=True)
    enabled = models.BooleanField(default=True)
    reuses = models.PositiveIntegerField(default=0)
    successes = models.PositiveIntegerField(default=0)
    misses = models.PositiveIntegerField(default=0)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-updated_at', '-pk']
        constraints = [
            models.UniqueConstraint(fields=['project', 'version', 'node', 'key'], name='automation_element_scope'),
        ]


class ScriptSource(models.Model):
    hidden_local = models.JSONField(default=list, blank=True)
    project = models.OneToOneField('projects.Project', on_delete=models.CASCADE)
    alias = models.CharField(max_length=100)


class ScriptRelease(models.Model):
    source_key = models.CharField(max_length=64, blank=True, default="")
    project = models.ForeignKey('projects.Project', on_delete=models.CASCADE)
    commit = models.CharField(max_length=64)
    repository = models.CharField(max_length=180)
    catalog = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)


class ScriptBinding(models.Model):
    release = models.ForeignKey(ScriptRelease, on_delete=models.CASCADE)
    version = models.ForeignKey('projects.Version', on_delete=models.CASCADE)
    key = models.CharField(max_length=128)
    fingerprint = models.CharField(max_length=64)
    title = models.CharField(max_length=255)
    reviewer = models.CharField(max_length=160)
    confirmed_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['release', 'version', 'key'], name='unique_asset_key'),
            models.UniqueConstraint(fields=['release', 'version', 'fingerprint'], name='unique_asset_case'),
        ]


class GitRepository(models.Model):
    project = models.ForeignKey('projects.Project', on_delete=models.CASCADE)
    name = models.CharField(max_length=90)
    url = models.CharField(max_length=500)
    branch = models.CharField(max_length=160, default='main')
    username = models.CharField(max_length=120, blank=True)
    secret = models.TextField(blank=True)
    auto = models.BooleanField(default=False)
    revision = models.CharField(max_length=64, blank=True)
    checked = models.DateTimeField(null=True)
    updated = models.DateTimeField(auto_now=True)

    @property
    def alias(self):
        return f'git:{self.pk}'

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['project', 'name'], name='git_repo_name'),
            models.UniqueConstraint(fields=['project', 'url', 'branch'], name='git_repo_remote'),
        ]


class GitSync(models.Model):
    project = models.ForeignKey('projects.Project', on_delete=models.CASCADE)
    repo = models.ForeignKey(GitRepository, on_delete=models.SET_NULL, null=True)
    alias = models.CharField(max_length=100)
    name = models.CharField(max_length=100)
    action = models.CharField(max_length=30)
    status = models.CharField(max_length=20, default='queued', db_index=True)
    message = models.CharField(max_length=300, blank=True)
    revision = models.CharField(max_length=64, blank=True)
    created = models.DateTimeField(auto_now_add=True)
    started = models.DateTimeField(null=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['project'], condition=models.Q(status__in=['queued','running']), name='git_project_one_sync')]
