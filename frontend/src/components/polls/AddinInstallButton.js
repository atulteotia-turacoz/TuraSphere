import React from 'react';
import { Download } from 'lucide-react';
import { macAddinInstallerUrl, windowsAddinInstallerUrl } from '../../services/api';

// Which installer this device needs: PowerPoint desktop runs on Mac and Windows only.
export function detectOs() {
  const ua = navigator.userAgent || '';
  const plat = (navigator.userAgentData?.platform || navigator.platform || '').toLowerCase();
  if (/iphone|ipad|ipod|android/i.test(ua)) return 'other';
  if (plat.includes('mac') || /Macintosh/.test(ua)) return 'mac';
  if (plat.includes('win') || /Windows/.test(ua)) return 'windows';
  return 'other';
}

const INSTALLERS = {
  mac: { label: 'Mac', href: () => macAddinInstallerUrl },
  windows: { label: 'Windows', href: windowsAddinInstallerUrl },
};

/**
 * One-time install of the PowerPoint add-in, for the device this page is open on
 * (Mac → .pkg, Windows → setup file), with a small link for the other one.
 */
export default function AddinInstallButton({ className = 'btn btn-outline', showOther = true, style }) {
  const os = detectOs();
  const main = INSTALLERS[os];
  const otherKey = os === 'windows' ? 'mac' : 'windows';
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 4, ...style }}>
      {main ? (
        <a className={className} href={main.href()} download style={{ justifyContent: 'center' }}
          title="Install once on this computer. PowerPoint then shows TuraQuant Live Poll under My Add-ins.">
          <Download size={15} /> Install PowerPoint add-in ({main.label})
        </a>
      ) : (
        <span style={{ fontSize: '0.85rem', color: 'var(--color-text-secondary)' }}>Open this page on a Mac or Windows PC to install the PowerPoint add-in.</span>
      )}
      {showOther && main && (
        <a href={INSTALLERS[otherKey].href()} download style={{ fontSize: '0.78rem', color: 'var(--color-text-light)', textAlign: 'center' }}>
          On {INSTALLERS[otherKey].label}? Get that installer
        </a>
      )}
    </div>
  );
}
