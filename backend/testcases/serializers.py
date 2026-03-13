from rest_framework import serializers
from django.utils import timezone

from .models import TestCase, TestCaseAttachment, TestCaseLog, TestCaseComment


class TestCaseCommentSerializer(serializers.ModelSerializer):
    author_name = serializers.CharField(source='author.username', read_only=True)
    can_edit = serializers.SerializerMethodField()

    class Meta:
        model = TestCaseComment
        fields = ['id', 'test_case', 'author', 'author_name', 'content', 'created_at', 'updated_at', 'can_edit']
        read_only_fields = ['id', 'author', 'created_at', 'updated_at', 'can_edit']

    def get_can_edit(self, obj):
        request = self.context.get('request')
        if not request or not request.user:
            return False
        
        # Admin can always edit? Or only author? Let's restrict to author as per requirement "members can ... modify".
        # But maybe admins should be able to moderate. 
        # The requirement says: "members can ... click publish, within 5 minutes modify".
        # This implies only the author within 5 minutes.
        
        if obj.author != request.user:
            return False
            
        # Check time (5 minutes = 300 seconds)
        time_diff = timezone.now() - obj.created_at
        return time_diff.total_seconds() < 300


class TestCaseAttachmentSerializer(serializers.ModelSerializer):
    file_url = serializers.SerializerMethodField()

    class Meta:
        model = TestCaseAttachment
        fields = ['id', 'test_case', 'file', 'file_url', 'name', 'size', 'uploaded_at']
        read_only_fields = ['id', 'uploaded_at', 'file_url']

    def get_file_url(self, obj):
        request = self.context.get('request')
        if obj.file and hasattr(obj.file, 'url'):
            if request:
                return request.build_absolute_uri(obj.file.url)
            return obj.file.url
        return None


class TestCaseLogSerializer(serializers.ModelSerializer):
    operator_name = serializers.CharField(source='operator.username', read_only=True)

    class Meta:
        model = TestCaseLog
        fields = ['id', 'test_case', 'operator', 'operator_name', 'action', 'content', 'created_at']
        read_only_fields = ['id', 'created_at']


class TestCaseListSerializer(serializers.ModelSerializer):
    """
    Optimized serializer for list views.
    Excludes large text fields and attachments to improve performance.
    """
    project_name = serializers.CharField(source='project.name', read_only=True)
    version_name = serializers.CharField(source='version.name', read_only=True)
    created_by_name = serializers.CharField(source='created_by.username', read_only=True)
    updated_by_name = serializers.CharField(source='updated_by.username', read_only=True)
    assigned_to_name = serializers.CharField(source='assigned_to.username', read_only=True)

    class Meta:
        model = TestCase
        fields = [
            'id',
            'project',
            'project_name',
            'version',
            'version_name',
            'module',
            'test_item',
            'title',
            # 'preconditions', # Excluded
            # 'steps',         # Excluded
            'test_data',     # Included but be careful with length
            'expected',      # Included but be careful with length
            'priority',
            'type',
            'status',
            'assigned_to',
            'assigned_to_name',
            # 'attachments',   # Excluded
            'created_by',
            'created_by_name',
            'updated_by',
            'updated_by_name',
            'created_at',
            'updated_at',
        ]
        read_only_fields = ['id', 'created_at', 'updated_at']


class TestCaseSerializer(serializers.ModelSerializer):
    project_name = serializers.CharField(source='project.name', read_only=True)
    version_name = serializers.CharField(source='version.name', read_only=True)
    created_by_name = serializers.CharField(source='created_by.username', read_only=True)
    updated_by_name = serializers.CharField(source='updated_by.username', read_only=True)
    deleted_by_name = serializers.CharField(source='deleted_by.username', read_only=True)
    assigned_to_name = serializers.CharField(source='assigned_to.username', read_only=True)
    attachments = TestCaseAttachmentSerializer(many=True, read_only=True)

    def validate_assigned_to(self, value):
        # Allow assignment if user is admin OR manager
        request = self.context.get('request')
        if request:
             user_role = getattr(request.user, 'role', '')
             if user_role not in ['admin', 'manager'] and not request.user.is_superuser:
                if self.instance:
                    if self.instance.assigned_to != value:
                        raise serializers.ValidationError("Only admins/managers can assign tasks.")
                else:
                    if value:
                         raise serializers.ValidationError("Only admins/managers can assign tasks.")
        return value

    class Meta:
        model = TestCase
        fields = [
            'id',
            'project',
            'project_name',
            'version',
            'version_name',
            'module',
            'test_item',
            'title',
            'preconditions',
            'steps',
            'test_data',
            'expected',
            'priority',
            'type',
            'status',
            'assigned_to',
            'assigned_to_name',
            'attachments',
            'created_by',
            'created_by_name',
            'updated_by',
            'updated_by_name',
            'deleted_by',
            'deleted_by_name',
            'created_at',
            'updated_at',
            'deleted_at',
        ]
        read_only_fields = ['id', 'created_at', 'updated_at']
