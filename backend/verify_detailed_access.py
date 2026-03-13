import urllib.request
import json
import sys

BASE_URL = "http://127.0.0.1:8000/api"

def get_token(username, password):
    url = f"{BASE_URL}/auth/token/"
    data = json.dumps({"username": username, "password": password}).encode('utf-8')
    req = urllib.request.Request(url, data=data, headers={'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(req) as response:
            return json.loads(response.read().decode())['access']
    except Exception as e:
        print(f"Login failed for {username}: {e}")
        return None

def api_request(method, endpoint, token=None, data=None):
    url = f"{BASE_URL}{endpoint}"
    headers = {'Content-Type': 'application/json'}
    if token:
        headers['Authorization'] = f'Bearer {token}'
    
    body = json.dumps(data).encode('utf-8') if data else None
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    
    try:
        with urllib.request.urlopen(req) as response:
            return response.getcode(), json.loads(response.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode())
    except Exception as e:
        return 500, str(e)

def main():
    print("--- Setting up environment ---")
    admin_token = get_token("admin", "admin123")
    
    # 1. Ensure '杨传龙' exists and get ID
    code, users = api_request("GET", "/users/", admin_token)
    yang = next((u for u in users['results'] if u['username'] == '杨传龙'), None)
    if not yang:
        print("User '杨传龙' not found!")
        return
    print(f"User '杨传龙' ID: {yang['id']}")

    # 2. Ensure there is a project and Yang is a member
    code, projects = api_request("GET", "/projects/", admin_token)
    project = None
    if projects['results']:
        project = projects['results'][0]
        # Check if member
        is_member = any(m['id'] == yang['id'] for m in project['members_info'])
        if not is_member:
            print(f"Adding Yang to project {project['id']}...")
            current_members = [m['id'] for m in project['members_info']]
            current_members.append(yang['id'])
            api_request("PATCH", f"/projects/{project['id']}/", admin_token, {
                "members": current_members
            })
    else:
        print("Creating new project...")
        code, project = api_request("POST", "/projects/", admin_token, {
            "name": "Test Project for View Access",
            "status": "active"
        })
        api_request("PATCH", f"/projects/{project['id']}/", admin_token, {
            "members": [yang['id']]
        })
    
    print(f"Target Project: {project['id']} - {project['name']}")

    # 3. Test Access as '杨传龙'
    print("\n--- Testing Access as 杨传龙 ---")
    yang_token = get_token("杨传龙", "password123")
    
    endpoints = [
        f"/projects/{project['id']}/",
        "/testcases/",
        f"/testcases/module-statistics/?project_id={project['id']}",
        "/testcases/dashboard-stats/",
        "/users/",
        "/users/?role=tester"
    ]

    for ep in endpoints:
        code, data = api_request("GET", ep, yang_token)
        status = "OK" if code == 200 else "FAIL"
        print(f"GET {ep}: {code} ({status})")
        if code != 200:
            print(f"Error: {data}")
        elif "module-statistics" in ep:
            print(f"Stats Keys: {data.keys()}")
            print(f"Overall: {data.get('overall')}")
            print(f"Users in Stats: {[u['username'] for u in data.get('users', [])]}")
        elif ep == "/testcases/":
            if data.get('results'):
                first_case = data['results'][0]
                print(f"First Case Assigned To: {first_case.get('assigned_to_name')}")
            else:
                print("No test cases found.")
        elif "users" in ep and not "?" in ep:
            print(f"Total Users: {data.get('count')}")

if __name__ == "__main__":
    main()
