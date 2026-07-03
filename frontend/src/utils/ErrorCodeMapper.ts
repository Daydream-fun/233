import i18n from "../i18n";

export function mapErrorCode(code: string, httpStatus?: number): string {
  const businessKey = `errors:business.${code}`;
  const businessVal = i18n.t(businessKey);
  if (businessVal !== businessKey) return businessVal;

  const okxKey = `errors:okx.${code}`;
  const okxVal = i18n.t(okxKey);
  if (okxVal !== okxKey) return okxVal;

  if (httpStatus) {
    const httpKey = `errors:http.${httpStatus}`;
    const httpVal = i18n.t(httpKey);
    if (httpVal !== httpKey) return httpVal;
  }

  return i18n.t("errors:unknown");
}
