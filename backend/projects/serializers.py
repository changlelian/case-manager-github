import re

from rest_framework import serializers

from .models import Project, ProjectCaseType, ProjectTestDevice, Version


class ProjectCaseTypeSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProjectCaseType
        fields = ['id', 'project', 'name', 'code', 'description', 'is_enabled',
                  'is_default', 'sort_order', 'created_at', 'updated_at']
        read_only_fields = ['id', 'is_default', 'created_at', 'updated_at']

    def to_internal_value(self, data):
        if 'is_default' in data:
            raise serializers.ValidationError({'is_default': '请使用“设为默认”操作修改默认类型'})
        return super().to_internal_value(data)

    def validate(self, attrs):
        instance = self.instance
        project = attrs.get('project', instance.project if instance else None)
        if instance and 'project' in attrs and project.pk != instance.project_id:
            raise serializers.ValidationError({'project': '不能修改所属项目'})
        if instance and 'code' in attrs and attrs['code'] != instance.code:
            raise serializers.ValidationError({'code': '类型代码创建后不可修改'})
        code = attrs.get('code', instance.code if instance else '')
        if not re.fullmatch(r'[a-z][a-z0-9_]*', code or ''):
            raise serializers.ValidationError({'code': '仅允许小写字母、数字和下划线，且以字母开头'})
        if instance and instance.is_default and attrs.get('is_enabled') is False:
            raise serializers.ValidationError({'is_enabled': '请先设置其他默认类型，再停用当前类型'})
        name = attrs.get('name', instance.name if instance else '')
        if not name or not name.strip():
            raise serializers.ValidationError({'name': '类型名称不能为空'})
        attrs['name'] = name.strip()
        existing = ProjectCaseType.objects.filter(project=project)
        if instance:
            existing = existing.exclude(pk=instance.pk)
        if existing.filter(code=code).exists():
            raise serializers.ValidationError({'code': '该项目已存在此类型代码'})
        if existing.filter(name=name.strip()).exists():
            raise serializers.ValidationError({'name': '该项目已存在此类型名称'})
        if existing.filter(code=name.strip()).exists():
            raise serializers.ValidationError({'name': '类型名称不能与其他类型的代码相同，以免导入时产生歧义'})
        if existing.filter(name=code).exists():
            raise serializers.ValidationError({'code': '类型代码不能与其他类型的名称相同，以免导入时产生歧义'})
        return attrs


class ProjectTestDeviceSerializer(serializers.ModelSerializer):
    project_name = serializers.CharField(source='project.name', read_only=True)

    class Meta:
        model = ProjectTestDevice
        fields = ['id', 'project', 'project_name', 'name', 'description', 'is_enabled']

    def validate_project(self, project):
        if self.instance and project.pk != self.instance.project_id:
            raise serializers.ValidationError('不能修改所属项目')
        return project


class VersionSerializer(serializers.ModelSerializer):
    project_name = serializers.CharField(source='project.name', read_only=True)
    category_display = serializers.CharField(source='get_category_display', read_only=True)

    def validate(self, attrs):
        project = attrs.get('project')
        if self.instance and project and project.pk != self.instance.project_id and self.instance.testcases.exists():
            raise serializers.ValidationError({'project': '该版本已有用例，不能转移到其他项目。'})
        return attrs

    class Meta:
        model = Version
        fields = [
            'id',
            'project',
            'project_name',
            'name',
            'category',
            'category_display',
            'description',
            'status',
            'start_date',
            'release_date',
            'created_at',
            'updated_at',
        ]
        read_only_fields = ['id', 'created_at', 'updated_at']


class ProjectVersionSerializer(VersionSerializer):
    case_count = serializers.IntegerField(read_only=True)

    class Meta(VersionSerializer.Meta):
        fields = [*VersionSerializer.Meta.fields, 'case_count']


class ProjectSerializer(serializers.ModelSerializer):
    owner_username = serializers.CharField(source='owner.username', read_only=True)
    department_name = serializers.CharField(source='department.name', read_only=True)
    members_info = serializers.SerializerMethodField()
    versions = ProjectVersionSerializer(many=True, read_only=True)

    class Meta:
        model = Project
        fields = [
            'id',
            'name',
            'code',
            'description',
            'department',
            'department_name',
            'owner',
            'owner_username',
            'members',
            'members_info',
            'versions',
            'status',
            'start_at',
            'end_at',
            'tags',
            'created_at',
            'updated_at',
        ]
        read_only_fields = ['id', 'created_at', 'updated_at', 'owner']

    def get_members_info(self, obj):
        return [{'id': u.id, 'username': u.username} for u in obj.members.all()]
