import type { CapacitorConfig } from "@capacitor/cli";

const serverUrl = process.env.CAPACITOR_SERVER_URL?.trim();

const config: CapacitorConfig = {
  appId: "com.smartdelivery.delaytracker",
  appName: "Smart Delivery Delay Tracker",
  webDir: "www",
  plugins: {
    SplashScreen: {
      launchShowDuration: 1200,
      backgroundColor: "#f3f7fc",
      androidScaleType: "CENTER_CROP",
    },
  },
  ...(serverUrl ? { server: { url: serverUrl, cleartext: false } } : {}),
};

export default config;
