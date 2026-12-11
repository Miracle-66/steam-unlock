param([string]$PreviewPath,[string]$SdkPath)
$ErrorActionPreference='Stop'
$root=Split-Path -Parent $PSScriptRoot
if(-not $PreviewPath){
    $assets=Join-Path $root 'build\preview-shell'
    $PreviewPath=Join-Path $assets 'desktop-unified.html'
    & node (Join-Path $root 'scripts\build-workbench.cjs') (Join-Path $assets 'workbench.html') $PreviewPath
    if($LASTEXITCODE -ne 0){throw 'Offline HTML generation failed.'}
}
if(-not $SdkPath){$SdkPath=Join-Path $env:USERPROFILE '.nuget\packages\microsoft.web.webview2\1.0.2903.40'}
$compiler=Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
$sdkCore=Join-Path $SdkPath 'lib\net462\Microsoft.Web.WebView2.Core.dll'
$sdkForms=Join-Path $SdkPath 'lib\net462\Microsoft.Web.WebView2.WinForms.dll'
$loader=Join-Path $SdkPath 'runtimes\win-x64\native\WebView2Loader.dll'
$icon=Join-Path $root 'extension\icons\icon.ico'
foreach($file in @($compiler,$PreviewPath,$sdkCore,$sdkForms,$loader,$icon)){
    if(-not (Test-Path -LiteralPath $file -PathType Leaf)){throw "Missing preview build input: $file. Use -PreviewPath or -SdkPath; no Steam payload is needed."}
}
$html=[IO.File]::ReadAllText((Resolve-Path -LiteralPath $PreviewPath).Path)
if(-not ($html.Contains("connect-src 'none'") -and $html.Contains('function seedUnified()') -and $html.Contains('function confirmClientChange()')) -or $html.Contains('function liveApi(')){
    throw 'Expected the offline unified preview, not the real workbench.'
}
$html=$html.Replace('Steam Unlock · 统一工作台','Steam Unlock · 离线体验版').Replace('>离线预览</span>','>离线体验版 · 不操作 Steam</span>')
$html=[regex]::Replace($html,'<a class="text-link" href="(?:original|desktop-classic)\.html">[^<]*</a>','')
$html=$html.Replace('离线模拟；手动点击来源会打开外部网站。','离线模拟；桌面体验版不打开外部网站。').Replace('网站在新窗口打开。下载后可回到「替换 Lua」预览文件；来源可能没有该 App ID。','桌面体验版不打开外部来源。仍可在「替换 Lua」中选择测试文件。')
$html=$html.Replace('<a href="${esc(href)}" target="_blank" rel="noopener noreferrer" data-source="${esc(x.name)}" data-appid="${g.id}" title="在浏览器打开此来源">${esc(x.name)} ${ico(''external'')}</a>', '<span title="离线体验版不打开外部网站">${esc(x.name)}</span>')
$chromeCss=[IO.File]::ReadAllText((Join-Path $PSScriptRoot 'chrome.css'))
$chromeHtml=[IO.File]::ReadAllText((Join-Path $PSScriptRoot 'chrome.html'))
$chromeJs=[IO.File]::ReadAllText((Join-Path $PSScriptRoot 'chrome.js'))
if(-not ($html.Contains('</style>') -and $html.Contains('</header>') -and $html.Contains('</script>'))){throw 'Preview markup has changed.'}
$toolbar=[regex]::new('(<header class="u-top">[\s\S]*?)(</header>)');if(-not $toolbar.IsMatch($html)){throw 'App toolbar is missing'}
$html=$toolbar.Replace($html,{param($m) $m.Groups[1].Value+$chromeHtml+$m.Groups[2].Value},1)
$html=$html.Replace('</style>',("`n"+$chromeCss+'</style>')).Replace('</script>',("`n"+$chromeJs+'</script>'))
$manifest=Join-Path $PSScriptRoot 'Preview.manifest'
$outDir=Join-Path $root 'dist-preview'; New-Item -ItemType Directory -Force -Path $outDir | Out-Null
$staging=Join-Path $env:TEMP ('SteamUnlockPreview-'+[guid]::NewGuid().ToString('N')+'.html');$compiled=[IO.Path]::ChangeExtension($staging,'.exe');$exe=Join-Path $outDir 'SteamUnlock-OfflinePreview.exe'
[IO.File]::WriteAllText($staging,$html,[Text.UTF8Encoding]::new($false))
$source=Get-ChildItem -LiteralPath $PSScriptRoot -Filter '*.cs' | ForEach-Object FullName
try {
    & $compiler /nologo /target:winexe /platform:x64 /optimize+ /codepage:65001 "/out:$compiled" "/win32icon:$icon" "/win32manifest:$manifest" "/reference:$sdkCore" "/reference:$sdkForms" /reference:System.Windows.Forms.dll /reference:System.Drawing.dll "/resource:$staging,preview.html" @source
    if($LASTEXITCODE -ne 0){throw 'Offline preview build failed.'}
    Copy-Item -LiteralPath $compiled -Destination $exe -Force -ErrorAction Stop
} finally { [IO.File]::Delete($staging); [IO.File]::Delete($compiled) }
Copy-Item -LiteralPath $sdkCore,$sdkForms,$loader -Destination $outDir -Force
foreach($name in 'LICENSE.txt','NOTICE.txt'){if(Test-Path -LiteralPath (Join-Path $SdkPath $name)){Copy-Item -LiteralPath (Join-Path $SdkPath $name) -Destination (Join-Path $outDir ('WebView2-'+$name)) -Force}}
if(Test-Path -LiteralPath (Join-Path $PSScriptRoot 'README.md')){Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'README.md') -Destination $outDir -Force}
Get-Item -LiteralPath $exe | Select-Object FullName,Length
