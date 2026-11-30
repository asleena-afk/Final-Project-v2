// The app logo. The image lives in frontend/public/logo.png (also used as the browser tab icon).
export default function Logo({ size = 34 }) {
  return <img src="/logo.png" width={size} height={size} alt="" aria-hidden="true" style={{ flexShrink: 0 }} />;
}
