from datetime import timezone as datetime_timezone


def utc_time(value):
    return value.astimezone(datetime_timezone.utc).isoformat().replace('+00:00', 'Z') if value else None


def user_data(user):
    return {'id': user.id, 'display_name': user.username} if user else None


def project_data(project):
    return {
        'id': project.id, 'code': project.code, 'name': project.name,
        'status': project.status, 'updated_at': utc_time(project.updated_at),
    }


def project_detail_data(project):
    return {
        **project_data(project),
        'description': project.description,
        'owner': user_data(project.owner),
        'department_id': project.department_id,
        'department_name': project.department.name if project.department_id else None,
        'start_at': project.start_at,
        'end_at': project.end_at,
        'tags': project.tags,
        'created_at': utc_time(project.created_at),
    }


def version_data(version, count):
    return {
        'id': version.id, 'project_id': version.project_id, 'project_name': version.project.name, 'name': version.name,
        'category': version.category, 'description': version.description,
        'status': version.status, 'start_date': version.start_date.isoformat() if version.start_date else None,
        'release_date': version.release_date.isoformat() if version.release_date else None,
        'created_at': utc_time(version.created_at), 'updated_at': utc_time(version.updated_at),
        'testcase_count': count,
    }


def case_type_data(item):
    return {
        'id': item.id, 'project_id': item.project_id, 'project_name': item.project.name, 'code': item.code,
        'name': item.name, 'description': item.description, 'is_enabled': item.is_enabled,
        'is_default': item.is_default, 'sort_order': item.sort_order,
        'updated_at': utc_time(item.updated_at),
    }


def case_data(case):
    type_map = {item.code: item.name for item in case.project.case_types.all()}
    return {
        'id': case.id, 'project_id': case.project_id, 'project_name': case.project.name,
        'library': case.version.category if case.version else None,
        'version_id': case.version_id, 'version_name': case.version.name if case.version else None,
        'module': case.module, 'test_item': case.test_item, 'title': case.title,
        'preconditions': case.preconditions, 'steps': case.steps, 'test_data': case.test_data,
        'expected': case.expected, 'priority': case.priority,
        'type_code': case.type, 'type_name': type_map.get(case.type, case.type),
        'execution_method': case.execution_method,
        'status': case.status, 'assignee': user_data(case.assigned_to),
        'created_by': user_data(case.created_by), 'updated_by': user_data(case.updated_by),
        'created_at': utc_time(case.created_at), 'updated_at': utc_time(case.updated_at),
    }


def comment_data(comment):
    return {
        'id': comment.id, 'testcase_id': comment.test_case_id,
        'author': user_data(comment.author), 'content': comment.content,
        'created_at': utc_time(comment.created_at), 'updated_at': utc_time(comment.updated_at),
    }


def log_data(log):
    return {
        'id': log.id, 'testcase_id': log.test_case_id,
        'operator': user_data(log.operator), 'action': log.action,
        'content': log.content, 'created_at': utc_time(log.created_at),
    }
