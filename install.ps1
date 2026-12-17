# Notorious maxer - Windows one-command installer / launcher
# Usage:
#   irm https://raw.githubusercontent.com/mitesh-yadav1/Notorious-Maxer/main/install.ps1 | iex

& {
  $ErrorActionPreference = "Continue"
  $prevProgress = $ProgressPreference
  $ProgressPreference = "SilentlyContinue"

  try {
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
  } catch {}

  $RepoUrl = "https://github.com/mitesh-yadav1/Notorious-Maxer.git"
  $ZipUrl  = "https://github.com/mitesh-yadav1/Notorious-Maxer/archive/refs/heads/main.zip"

  function Write-Step($tag, $msg, $color = "Cyan") {
    Write-Host ("  [{0,-7}] " -f $tag) -ForegroundColor $color -NoNewline
    Write-Host $msg
  }

  function Test-IsAdmin {
    try {
      $id = [Security.Principal.WindowsIdentity]::GetCurrent()
      $pr = New-Object Security.Principal.WindowsPrincipal($id)
      return $pr.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
    } catch {
      return $false
    }
  }

  function Update-SessionPath {
    $parts = New-Object System.Collections.Generic.List[string]
    $seen  = New-Object "System.Collections.Generic.HashSet[string]" ([System.StringComparer]::OrdinalIgnoreCase)

    $addDir = {
      param([string]$dir)
      if ([string]::IsNullOrWhiteSpace($dir)) { return }
      $d = [Environment]::ExpandEnvironmentVariables($dir.Trim()).TrimEnd("\")
      if ($d -and (Test-Path -LiteralPath $d -PathType Container) -and $seen.Add($d)) {
        $parts.Add($d)
      }
    }

    foreach ($p in ($env:PATH -split ";")) { & $addDir $p }

    foreach ($regPath in @(
      "HKLM:\SYSTEM\CurrentControlSet\Control\Session Manager\Environment",
      "HKCU:\Environment"
    )) {
      try {
        $val = (Get-ItemProperty -LiteralPath $regPath -Name Path -ErrorAction Stop).Path
        foreach ($p in ($val -split ";")) { & $addDir $p }
      } catch {}
    }

    & $addDir "$env:LOCALAPPDATA\Microsoft\WinGet\Links"
    & $addDir "$env:ProgramFiles\nodejs"
    & $addDir "$env:ProgramFiles\Git\cmd"
    & $addDir "$env:ProgramData\chocolatey\bin"

    if (Test-Path -LiteralPath "$env:LOCALAPPDATA\Microsoft\WinGet\Packages") {
      Get-ChildItem -LiteralPath "$env:LOCALAPPDATA\Microsoft\WinGet\Packages" -Filter "Gyan.FFmpeg*" -Directory -ErrorAction SilentlyContinue |
        ForEach-Object {
          Get-ChildItem -LiteralPath $_.FullName -Filter "bin" -Directory -Recurse -ErrorAction SilentlyContinue |
            ForEach-Object { & $addDir $_.FullName }
        }
    }

    foreach ($root in @("$env:LOCALAPPDATA\Programs\Python", "$env:ProgramFiles")) {
      if (Test-Path -LiteralPath $root) {
        Get-ChildItem -LiteralPath $root -Filter "Python3*" -Directory -ErrorAction SilentlyContinue |
          ForEach-Object {
            & $addDir $_.FullName
            & $addDir (Join-Path $_.FullName "Scripts")
          }
      }
    }

    $env:PATH = ($parts -join ";")
  }

  function Install-WithPkgMgr {
    param(
      [string]$Label,
      [string]$WingetId,
      [string]$ChocoPkg,
      [switch]$UserPortable
    )

    $wg = Get-Command winget.exe -ErrorAction SilentlyContinue
    if ($wg) {
      if ($UserPortable -and (Test-IsAdmin)) {
        Write-Step "WARN" "Running PowerShell as Administrator can block winget portable user installs ($Label)." "Yellow"
      }
      Write-Step "INSTALL" "Installing $Label via winget..." "Yellow"
      & $wg.Source install --id $WingetId --exact --silent --accept-package-agreements --accept-source-agreements --disable-interactivity
      if ($LASTEXITCODE -eq 0) {
        Update-SessionPath
        return $true
      }
      Write-Step "WARN" "winget returned exit code $LASTEXITCODE for $Label." "Yellow"
      if ($UserPortable -and (Test-IsAdmin)) {
        Write-Step "HINT" "If winget blocked $Label because this terminal is elevated, re-run from a normal (non-admin) PowerShell." "Yellow"
      }
    }

    $choco = Get-Command choco.exe -ErrorAction SilentlyContinue
    if ($choco -and $ChocoPkg) {
      Write-Step "INSTALL" "Installing $Label via Chocolatey..." "Yellow"
      & $choco.Source install $ChocoPkg -y
      if ($LASTEXITCODE -eq 0) {
        Update-SessionPath
        return $true
      }
    }

    return $false
  }

  function Find-Python {
    $probe = "import sys; v=sys.version_info; print(f'{v[0]}.{v[1]}.{v[2]}'); print(sys.executable); sys.exit(0 if (v[0],v[1]) >= (3,9) else 2)"
    $candidates = New-Object System.Collections.Generic.List[object]

    $pyCmd = Get-Command py.exe -ErrorAction SilentlyContinue
    if ($pyCmd) { $candidates.Add(@($pyCmd.Source, "-3")) }

    foreach ($name in @("python.exe", "python3.exe")) {
      $cmd = Get-Command $name -ErrorAction SilentlyContinue
      if ($cmd -and ($cmd.Source -notlike "*\Microsoft\WindowsApps\*")) {
        $candidates.Add(@($cmd.Source))
      }
    }

    foreach ($root in @("$env:LOCALAPPDATA\Programs\Python", "$env:ProgramFiles")) {
      if (Test-Path -LiteralPath $root) {
        Get-ChildItem -LiteralPath $root -Filter "Python3*" -Directory -ErrorAction SilentlyContinue |
          Sort-Object Name -Descending |
          ForEach-Object {
            $exe = Join-Path $_.FullName "python.exe"
            if (Test-Path -LiteralPath $exe) { $candidates.Add(@($exe)) }
          }
      }
    }

    foreach ($cand in $candidates) {
      $exe = $cand[0]
      $args = @()
      if ($cand.Count -gt 1) { $args += $cand[1..($cand.Count - 1)] }
      $out = & $exe @args -c $probe 2>$null
      if ($LASTEXITCODE -eq 0 -and $out -and $out.Count -ge 2) {
        $resolvedExe = ($out[1] | Out-String).Trim()
        if ($resolvedExe -and (Test-Path -LiteralPath $resolvedExe)) {
          return [PSCustomObject]@{ Exe = $resolvedExe; Version = ($out[0] | Out-String).Trim() }
        }
      }
    }
    return $null
  }

  function Find-Node {
    foreach ($cand in @(
      (Get-Command node.exe -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source -ErrorAction SilentlyContinue),
      "$env:ProgramFiles\nodejs\node.exe"
    )) {
      if (-not $cand -or -not (Test-Path -LiteralPath $cand)) { continue }
      $verRaw = (& $cand --version 2>$null | Out-String).Trim()
      if ($verRaw -match "^v(\d+)\.(\d+)\.(\d+)") {
        $maj = [int]$Matches[1]
        $min = [int]$Matches[2]
        $ok = ($maj -gt 22) -or ($maj -eq 22 -and $min -ge 18)
        if ($ok) {
          $npmPath = Join-Path (Split-Path $cand -Parent) "npm.cmd"
          if (-not (Test-Path -LiteralPath $npmPath)) {
            $npmCmd = Get-Command npm.cmd -ErrorAction SilentlyContinue
            if ($npmCmd) { $npmPath = $npmCmd.Source } else { $npmPath = $null }
          }
          if ($npmPath) {
            return [PSCustomObject]@{ Node = $cand; Npm = $npmPath; Version = $verRaw }
          }
        }
      }
    }
    return $null
  }

  function Find-Ffmpeg {
    $candidates = New-Object System.Collections.Generic.List[string]
    if ($env:FFMPEG_PATH) { $candidates.Add($env:FFMPEG_PATH) }
    $ffCmd = Get-Command ffmpeg.exe -ErrorAction SilentlyContinue
    if ($ffCmd) { $candidates.Add($ffCmd.Source) }

    foreach ($exe in $candidates) {
      if (-not $exe -or -not (Test-Path -LiteralPath $exe)) { continue }
      $verLines = & $exe -version 2>$null
      $verCode = $LASTEXITCODE
      $verOut = ($verLines | Select-Object -First 1 | Out-String).Trim()
      if ($verCode -ne 0 -or -not $verOut) { continue }
      $encLines = & $exe -hide_banner -encoders 2>$null
      $encCode = $LASTEXITCODE
      $encOut = ($encLines | Out-String)
      if ($encCode -eq 0 -and $encOut -match "\slibx264\s") {
        $isDev = $verOut -match "^ffmpeg version N-\S+"
        return [PSCustomObject]@{ Exe = $exe; Version = $verOut; IsDev = $isDev }
      }
    }
    return $null
  }

  try {
    Write-Host ""
    Write-Host "  Notorious maxer - Setup" -ForegroundColor Yellow
    Write-Host "  ----------------------------------------" -ForegroundColor DarkGray

    Update-SessionPath

    # 1. Resolve target directory (use current directory if already inside the repo)
    $cwd = (Get-Location).Path
    if ((Test-Path -LiteralPath (Join-Path $cwd "NotoriousMaxer.py")) -and
        (Test-Path -LiteralPath (Join-Path $cwd "Streamer\package.json"))) {
      $installDir = $cwd
    } elseif ($env:NOTORIOUS_MAXER_DIR) {
      $installDir = $env:NOTORIOUS_MAXER_DIR
    } else {
      $installDir = Join-Path $HOME "notorious-maxer"
    }

    $hasRepo = (Test-Path -LiteralPath (Join-Path $installDir "NotoriousMaxer.py")) -and
               (Test-Path -LiteralPath (Join-Path $installDir "Streamer\package.json"))

    if ($hasRepo) {
      Write-Step "OK" "Project already present at $installDir - skipping download" "Green"
    } else {
      Write-Step "FETCH" "Installing project to $installDir..." "Cyan"
      $git = Get-Command git.exe -ErrorAction SilentlyContinue
      $dirEmpty = (-not (Test-Path -LiteralPath $installDir)) -or
                  (-not (Get-ChildItem -LiteralPath $installDir -Force -ErrorAction SilentlyContinue))
      if ($git -and $dirEmpty) {
        & $git.Source clone --depth 1 $RepoUrl $installDir
        if ($LASTEXITCODE -ne 0) { throw "git clone failed with exit code $LASTEXITCODE" }
      } else {
        $tmpZip = Join-Path $env:TEMP ("notorious-maxer-" + [guid]::NewGuid().ToString("N") + ".zip")
        $tmpExt = Join-Path $env:TEMP ("notorious-maxer-" + [guid]::NewGuid().ToString("N"))
        try {
          Invoke-WebRequest -Uri $ZipUrl -OutFile $tmpZip -UseBasicParsing
          Expand-Archive -LiteralPath $tmpZip -DestinationPath $tmpExt -Force
          $inner = Get-ChildItem -LiteralPath $tmpExt -Directory | Select-Object -First 1
          if (-not $inner) { throw "Downloaded archive had no root folder." }
          if (-not (Test-Path -LiteralPath $installDir)) {
            New-Item -ItemType Directory -Path $installDir -Force | Out-Null
          }
          Get-ChildItem -LiteralPath $inner.FullName -Force | ForEach-Object {
            Copy-Item -LiteralPath $_.FullName -Destination $installDir -Recurse -Force
          }
        } finally {
          Remove-Item -LiteralPath $tmpZip -Force -ErrorAction SilentlyContinue
          Remove-Item -LiteralPath $tmpExt -Recurse -Force -ErrorAction SilentlyContinue
        }
      }
      if (-not (Test-Path -LiteralPath (Join-Path $installDir "NotoriousMaxer.py"))) {
        throw "NotoriousMaxer.py not found in $installDir after download."
      }
      Write-Step "OK" "Project downloaded to $installDir" "Green"
    }

    # 2. Check / install Python >= 3.9 + pip
    $pyInfo = Find-Python
    if ($pyInfo) {
      Write-Step "OK" "Python $($pyInfo.Version) already installed ($($pyInfo.Exe)) - skipping" "Green"
    } else {
      if (-not (Install-WithPkgMgr -Label "Python 3.12" -WingetId "Python.Python.3.12" -ChocoPkg "python312")) {
        throw "Python 3.9+ is required and could not be installed automatically. Install Python from https://www.python.org/downloads/ and re-run."
      }
      $pyInfo = Find-Python
      if (-not $pyInfo) {
        throw "Python was installed, but python.exe was not detected in this session. Open a new PowerShell window and run the command again."
      }
      Write-Step "OK" "Installed Python $($pyInfo.Version)" "Green"
    }

    & $pyInfo.Exe -m pip --version *> $null
    if ($LASTEXITCODE -ne 0) {
      Write-Step "PIP" "Bootstrapping pip..." "Yellow"
      & $pyInfo.Exe -m ensurepip --upgrade
      if ($LASTEXITCODE -ne 0) { throw "Failed to initialize pip." }
    }

    # 3. Check / install Python packages (requirements.txt)
    $pyDepCheck = "import importlib.metadata as md, re, sys, websockets, davey; assert hasattr(davey.DaveSession, 'prepare_transition'); assert tuple(int(p) for p in re.findall(r'\d+', md.version('davey'))[:2]) >= (0, 2); (sys.version_info < (3, 10) or __import__('truststore'))"
    & $pyInfo.Exe -c $pyDepCheck 2>$null
    if ($LASTEXITCODE -eq 0) {
      Write-Step "OK" "Python packages (websockets, davey, truststore) already satisfied - skipping" "Green"
    } else {
      $reqPath = Join-Path $installDir "requirements.txt"
      Write-Step "PIP" "Installing Python packages from requirements.txt..." "Yellow"
      & $pyInfo.Exe -m pip install -r $reqPath --disable-pip-version-check
      if ($LASTEXITCODE -ne 0) { throw "pip install -r requirements.txt failed." }
      Write-Step "OK" "Python packages installed" "Green"
    }

    # 4. Check / install Node.js >= 22.18 + npm
    $nodeInfo = Find-Node
    if ($nodeInfo) {
      Write-Step "OK" "Node.js $($nodeInfo.Version) already installed - skipping" "Green"
    } else {
      if (-not (Install-WithPkgMgr -Label "Node.js LTS" -WingetId "OpenJS.NodeJS.LTS" -ChocoPkg "nodejs-lts")) {
        throw "Node.js 22.18+ is required for Streaming and could not be installed automatically. Install from https://nodejs.org and re-run."
      }
      $nodeInfo = Find-Node
      if (-not $nodeInfo) {
        throw "Node.js was installed, but node.exe >= 22.18 was not detected in this session. Open a new PowerShell window and run the command again."
      }
      Write-Step "OK" "Installed Node.js $($nodeInfo.Version)" "Green"
    }

    # 5. Check / install FFmpeg (with libx264)
    $ffInfo = Find-Ffmpeg
    if ($ffInfo) {
      Write-Step "OK" "ffmpeg already installed with libx264 ($($ffInfo.Exe)) - skipping" "Green"
      if ($ffInfo.IsDev) {
        Write-Step "WARN" "Installed ffmpeg is a development build (N-...); switch to a release build if streams keep restarting." "Yellow"
      }
    } else {
      $ffOk = Install-WithPkgMgr -Label "ffmpeg" -WingetId "Gyan.FFmpeg" -ChocoPkg "ffmpeg" -UserPortable
      $ffInfo = Find-Ffmpeg
      if (-not $ffOk -or -not $ffInfo) {
        Write-Step "WARN" "ffmpeg (with libx264) could not be installed automatically here. Run 'winget install --id Gyan.FFmpeg -e' in a normal (non-admin) terminal, then launch Streaming." "Yellow"
      } else {
        Write-Step "OK" "Installed ffmpeg ($($ffInfo.Exe))" "Green"
      }
    }

    # 6. Check / install Streamer npm dependencies (pinned in Streamer/package.json)
    $streamerDir = Join-Path $installDir "Streamer"
    $pkgJsonPath = Join-Path $streamerDir "package.json"
    $pkgJson = Get-Content -LiteralPath $pkgJsonPath -Raw -Encoding UTF8 | ConvertFrom-Json
    $npmMissing = $false
    foreach ($prop in $pkgJson.dependencies.PSObject.Properties) {
      $pkgName = $prop.Name
      $wantVer = ([string]$prop.Value).TrimStart("^~=")
      $modPkg  = Join-Path $streamerDir ("node_modules\" + ($pkgName -replace "/", "\") + "\package.json")
      if (-not (Test-Path -LiteralPath $modPkg)) { $npmMissing = $true; break }
      try {
        $gotVer = [string]((Get-Content -LiteralPath $modPkg -Raw -Encoding UTF8 | ConvertFrom-Json).version)
        if ($gotVer -ne $wantVer) { $npmMissing = $true; break }
      } catch {
        $npmMissing = $true; break
      }
    }

    if (-not $npmMissing) {
      Write-Step "OK" "Streamer npm packages already satisfied - skipping" "Green"
    } else {
      Write-Step "NPM" "Installing Streamer dependencies in $streamerDir..." "Yellow"
      & $nodeInfo.Npm install --prefix $streamerDir --no-audit --no-fund
      if ($LASTEXITCODE -ne 0) { throw "npm install failed in $streamerDir." }
      Write-Step "OK" "Streamer npm packages installed" "Green"
    }

    Write-Host ""
    Write-Host "  Setup complete! Project directory: $installDir" -ForegroundColor Green
    Write-Host ("  Run anytime with: cd `"{0}`"; & `"{1}`" NotoriousMaxer.py" -f $installDir, $pyInfo.Exe) -ForegroundColor DarkGray
    Write-Host ""

    if ([Environment]::UserInteractive -and -not $env:NOTORIOUS_NO_LAUNCH -and -not $env:CI) {
      try {
        if (-not [Console]::IsInputRedirected) {
          $ans = Read-Host "  Start Notorious maxer now? [Y/n]"
          if ([string]::IsNullOrWhiteSpace($ans) -or $ans -match "^[yY]") {
            Push-Location $installDir
            try {
              & $pyInfo.Exe (Join-Path $installDir "NotoriousMaxer.py")
            } finally {
              Pop-Location
            }
          }
        }
      } catch {}
    }
  } finally {
    $ProgressPreference = $prevProgress
  }
}
