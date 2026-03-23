from rest_framework import serializers

from .models import Project, Version


class VersionSerializer(serializers.ModelSerializer):
    project_name = serializers.CharField(source='project.name', read_only=True)
    category_display = serializers.CharField(source='get_category_display', read_only=True)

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


class ProjectSerializer(serializers.ModelSerializer):
    owner_username = serializers.CharField(source='owner.username', read_only=True)
    department_name = serializers.CharField(source='department.name', read_only=True)
    members_info = serializers.SerializerMethodField()
    versions = VersionSerializer(many=True, read_only=True)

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
