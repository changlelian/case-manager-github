import os
import zipfile
import datetime

def backup_project(source_dir, output_filename):
    ignore_dirs = {'.runtime', '.venv', 'node_modules', '__pycache__', '.git', '.idea', '.vscode', 'dist'}
    ignore_extensions = {'.pyc', '.pyo', '.pyd', '.db-journal', '.sqlite3-journal', '.log'}
    
    with zipfile.ZipFile(output_filename, 'w', zipfile.ZIP_DEFLATED) as zipf:
        for root, dirs, files in os.walk(source_dir):
            # Modify dirs in-place to skip ignored directories
            dirs[:] = [d for d in dirs if d not in ignore_dirs]
            
            for file in files:
                if any(file.endswith(ext) for ext in ignore_extensions):
                    continue
                if file in {'.env', '.ai-model-encryption.key', os.path.basename(output_filename)}:
                    continue
                if file == 'db.sqlite3': # Optional: Decide whether to backup DB
                     pass # Let's include DB for safety, unless it's huge, but typically safe to include for small projects
                
                file_path = os.path.join(root, file)
                arcname = os.path.relpath(file_path, start=source_dir)
                print(f"Adding {arcname}")
                zipf.write(file_path, arcname)

if __name__ == "__main__":
    project_root = r"c:\Users\71013\Desktop\test-manager"
    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    output_zip = os.path.join(project_root, f"project_backup_{timestamp}.zip")
    
    print(f"Starting backup of {project_root} to {output_zip}...")
    backup_project(project_root, output_zip)
    print("Backup completed successfully.")
