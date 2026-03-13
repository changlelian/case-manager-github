import urllib.request
import json
import sys

BASE_URL = "http://127.0.0.1:8000/api"

def get_token(username, password):
    url = f"{BASE_URL}/auth/token/"
    # Ensure proper encoding for non-ASCII username
    data = json.dumps({"username": username, "password": password}).encode('utf-8')
    req = urllib.request.Request(url, data=data, headers={'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(req) as response:
            return json.loads(response.read().decode())['access']
    except Exception as e:
        print(f"Login failed for {username}: {e}")
        return None

def api_request(method, endpoint, token=None):
    url = f"{BASE_URL}{endpoint}"
    headers = {'Content-Type': 'application/json'}
    if token:
        headers['Authorization'] = f'Bearer {token}'
    
    req = urllib.request.Request(url, headers=headers, method=method)
    
    try:
        with urllib.request.urlopen(req) as response:
            return response.getcode(), json.loads(response.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode())
    except Exception as e:
        print(f"Request error: {e}")
        return 500, str(e)

def main():
    username = "杨传龙"
    print(f"Testing access for user: {username}")
    token = get_token(username, "password123")
    if not token:
        return

    # Check Projects
    code, data = api_request("GET", "/projects/", token)
    print(f"GET /projects/: {code}")
    
    # Check TestCases
    code, data = api_request("GET", "/testcases/", token)
    print(f"GET /testcases/: {code}")

    # Check Users (Suspect this might be the issue)
    code, data = api_request("GET", "/users/", token)
    print(f"GET /users/: {code}")

if __name__ == "__main__":
    main()
