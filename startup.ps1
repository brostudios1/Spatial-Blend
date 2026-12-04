# SpatialBlend One-Click Windows Launcher
$ProjectDir = $PSScriptRoot
$BlenderExe = "C:\Program Files\Blender Foundation\Blender 5.3\blender.exe"

# Automatically finds your Godot console executable inside C:\Program Files\Godot*
$GodotExe = Get-ChildItem -Path "C:\Program Files\Godot*" -Filter "*console.exe" -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty FullName

if (-not $GodotExe) {
    Write-Error "Could not find Godot *console.exe inside C:\Program Files\Godot. Update `$GodotExe with your exact path."
    exit 1
}

# 1. Start the Relay Server in its own PowerShell window
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$ProjectDir'; python relay_server\relay.py --host 0.0.0.0 --port 8765"

# Wait 2 seconds for the WebSocket port to bind
Start-Sleep -Seconds 2

# 2. Start Blender 5.3 Host Worker in its own PowerShell window
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$ProjectDir'; & '$BlenderExe' --python blender_host\host_worker.py -- --relay ws://127.0.0.1:8765 --room studio-1"

# Wait 4 seconds for Blender to initialize and connect to the relay
Start-Sleep -Seconds 4

# 3. Launch SpatialBlend directly in Godot (equivalent to opening the project and pressing F5)
Start-Process -FilePath $GodotExe -ArgumentList "--path", "$ProjectDir\spatial_client"