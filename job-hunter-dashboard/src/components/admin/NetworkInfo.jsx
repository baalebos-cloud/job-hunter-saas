/* eslint-disable react/prop-types -- the project does not use the prop-types package */
// How an IP's location should be read: the network that owns it, whether it is a
// VPN or hosting provider (then the city is the server's, not the person's), and
// whether the browser's time zone points to another country.
import { Chip } from './ui';

export const isVpn = (network) => network?.type === 'hosting';

export function networkTitle(network) {
  if (!network) return '';
  const owner = [network.org, network.asn ? `AS${network.asn}` : null].filter(Boolean).join(' · ');
  if (network.type === 'hosting') return `${owner}. A VPN, cloud or hosting network: the location is the server's, not the person's.`;
  if (network.type === 'mobile') return `${owner}. A mobile network: many people can share one address.`;
  return owner;
}

export function NetworkChip({ network, short = false }) {
  if (!network?.type || network.type === 'isp') return null;
  return network.type === 'hosting'
    ? <Chip tone="amber" title={networkTitle(network)}>{short ? 'VPN' : 'VPN or hosting'}</Chip>
    : <Chip tone="slate" title={networkTitle(network)}>Mobile</Chip>;
}

export function TimezoneChip({ timezone, mismatch }) {
  if (!timezone || !mismatch) return null;
  return <Chip tone="red" title="The browser's time zone is in a different country than the IP address, a common sign of a VPN.">
    Time zone {timezone.replace(/_/g, ' ')}</Chip>;
}

/** Location cell: "VPN exit · Paris, France" for VPN/hosting networks, approximate otherwise. */
export function Place({ location, network, timezone, mismatch }) {
  const vpn = isVpn(network);
  return (
    <div className="space-y-1" title={networkTitle(network)}>
      <div className={vpn ? 'text-slate-500' : ''}>{location ? (vpn ? `VPN exit · ${location}` : location) : '—'}</div>
      {(network?.type && network.type !== 'isp') || mismatch ? (
        <div className="flex flex-wrap gap-1"><NetworkChip network={network} /><TimezoneChip timezone={timezone} mismatch={mismatch} /></div>
      ) : null}
    </div>
  );
}
