// Sends the browser's time zone (e.g. "Africa/Lagos") with sign-in and sign-up
// requests only. The owner's security log compares it with the IP's country:
// a mismatch is a common sign of a VPN. Only the time-zone name is sent.
import axios from 'axios';

const AUTH_PATH = /\/(auth|hr-auth)\/(login|signup|register)/;

export function clientTimezone() {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || null;
  } catch {
    return null;
  }
}

export function installTimezoneHeader(client = axios) {
  client.interceptors.request.use((config) => {
    const tz = clientTimezone();
    if (tz && AUTH_PATH.test(config.url || '')) {
      config.headers = config.headers || {};
      config.headers['X-Client-Timezone'] = tz;
    }
    return config;
  });
}
