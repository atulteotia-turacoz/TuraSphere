import React, { useState } from 'react';
import { Download, Copy, Check, Terminal } from 'lucide-react';
import { macAddinInstallerUrl, windowsAddinInstallerUrl, macAddinInstallCommand } from '../../services/api';

// Which installer this device needs: PowerPoint desktop runs on Mac and Windows only.
export function detectOs() {
  const ua = navigator.userAgent || '';
  const plat = (navigator.userAgentData?.platform || navigator.platform || '').toLowerCase();
  if (/iphone|ipad|ipod|android/i.test(ua)) return 'other';
  if (plat.includes('mac') || /Macintosh/.test(ua)) return 'mac';
  if (plat.includes('win') || /Windows/.test(ua)) return 'windows';
  return 'other';
}

/**
 * Mac: the downloaded .pkg is unsigned, so macOS Gatekeeper refuses to open it. The
 * main path is a one-line Terminal command (nothing downloaded through the browser,
 * so nothing quarantined); the .pkg stays as a fallback (right-click → Open).
 */
function MacInstall({ className }) {
  const [copied, setCopied] = useState(false);
  const cmd = macAddinInstallCommand();
  const copy = async () => {
    try { await navigator.clipboard.writeText(cmd); } catch {
      const t = document.createElement('textarea'); t.value = cmd; document.body.appendChild(t); t.select();
      document.execCommand('copy'); t.remove();
    }
    setCopied(true); setTimeout(() => setCopied(false), 2500);
  };
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
      <button type="button" className={className} onClick={copy} style={{ justifyContent: 'center' }}
        title="Copies a one-line install command. Paste it in Terminal and press Return.">
        {copied ? <Check size={15} /> : <Copy size={15} />} {copied ? 'Copied! Paste it in Terminal' : 'Copy Mac install command'}
      </button>
      <div style={{ fontSize: '0.76rem', color: 'var(--color-text-secondary)', lineHeight: 1.45 }}>
        <Terminal size={12} style={{ verticalAlign: '-2px' }} /> Open <strong>Terminal</strong> (⌘ Space → “Terminal”), paste, press <strong>Return</strong>. It closes PowerPoint; open it again.
      </div>
      <code style={{ fontSize: '0.7rem', background: 'var(--color-bg, #F1F5F9)', padding: '6px 8px', borderRadius: 6, wordBreak: 'break-all', userSelect: 'all' }}>{cmd}</code>
      <a href={macAddinInstallerUrl} download style={{ fontSize: '0.74rem', color: 'var(--color-text-light)', textAlign: 'center' }}
        title="macOS blocks this unsigned installer on a normal double-click: right-click it → Open → Open.">
        Or the .pkg installer (right-click → Open)
      </a>
    </div>
  );
}

/**
 * One-time install of the PowerPoint add-in, for the device this page is open on,
 * with a small link for the other one.
 */
export default function AddinInstallButton({ className = 'btn btn-outline', showOther = true, style }) {
  const os = detectOs();
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 4, ...style }}>
      {os === 'mac' ? <MacInstall className={className} /> : os === 'windows' ? (
        <a className={className} href={windowsAddinInstallerUrl()} download style={{ justifyContent: 'center' }}
          title="Install once on this computer. PowerPoint then shows TuraQuant Poll on the Home tab.">
          <Download size={15} /> Install PowerPoint add-in (Windows)
        </a>
      ) : (
        <span style={{ fontSize: '0.85rem', color: 'var(--color-text-secondary)' }}>Open this page on a Mac or Windows PC to install the PowerPoint add-in.</span>
      )}
      {showOther && os === 'windows' && (
        <details style={{ fontSize: '0.78rem', color: 'var(--color-text-light)', textAlign: 'center' }}>
          <summary style={{ cursor: 'pointer' }}>On a Mac? Get the Mac command</summary>
          <div style={{ marginTop: 6, textAlign: 'left' }}><MacInstall className={className} /></div>
        </details>
      )}
      {showOther && os === 'mac' && (
        <a href={windowsAddinInstallerUrl()} download style={{ fontSize: '0.78rem', color: 'var(--color-text-light)', textAlign: 'center' }}>
          On Windows? Get that installer
        </a>
      )}
    </div>
  );
}
