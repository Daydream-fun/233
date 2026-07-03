import i18n from "../i18n";

export function translateRegime(regime: string): string {
  const key = `hud:regime.${regime}`;
  const translated = i18n.t(key);
  return translated === key ? regime : translated;
}

export function translateService(service: string): string {
  const key = `nav:service.${service}`;
  const translated = i18n.t(key);
  return translated === key ? service : translated;
}

export function translateAlertLevel(level: string): string {
  const key = `alerts:level.${level}`;
  const translated = i18n.t(key);
  return translated === key ? level : translated;
}

export function translateSide(side: string): string {
  const key = `common:side.${side}`;
  const translated = i18n.t(key);
  return translated === key ? side : translated;
}

export function translateKernelStatus(status: string): string {
  const key = `settings:kernel_status.${status}`;
  const translated = i18n.t(key);
  return translated === key ? status : translated;
}