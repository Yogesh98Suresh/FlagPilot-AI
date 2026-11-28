export const MAX_PROPOSED_VALUE_BYTES = 16 * 1024;

export interface FormattedValue {
  preview: string;
  full: string;
  kind: string;
  isMultiline: boolean;
  isEmptyString: boolean;
}

export function formatFeatureValue(value: unknown): FormattedValue {
  if (value === null) {
    return {
      preview: "null",
      full: "null",
      kind: "null",
      isMultiline: false,
      isEmptyString: false,
    };
  }
  if (value === undefined) {
    return {
      preview: "undefined",
      full: "undefined",
      kind: "undefined",
      isMultiline: false,
      isEmptyString: false,
    };
  }
  if (typeof value === "boolean") {
    const str = value ? "true" : "false";
    return {
      preview: str,
      full: str,
      kind: "boolean",
      isMultiline: false,
      isEmptyString: false,
    };
  }
  if (typeof value === "number") {
    const str = Object.is(value, -0) ? "0" : String(value);
    return {
      preview: str,
      full: str,
      kind: "number",
      isMultiline: false,
      isEmptyString: false,
    };
  }
  if (typeof value === "string") {
    if (value.length === 0) {
      return {
        preview: '"" (empty)',
        full: '""',
        kind: "string (empty)",
        isMultiline: false,
        isEmptyString: true,
      };
    }
    return {
      preview: value,
      full: value,
      kind: "string",
      isMultiline: value.includes("\n") || value.length > 72,
      isEmptyString: false,
    };
  }
  if (Array.isArray(value)) {
    try {
      return {
        preview: JSON.stringify(value),
        full: JSON.stringify(value, null, 2),
        kind: `array (${value.length})`,
        isMultiline: true,
        isEmptyString: false,
      };
    } catch {
      return {
        preview: "[Array]",
        full: String(value),
        kind: "array",
        isMultiline: false,
        isEmptyString: false,
      };
    }
  }
  if (typeof value === "object") {
    const keys = Object.keys(value as Record<string, unknown>);
    try {
      return {
        preview: JSON.stringify(value),
        full: JSON.stringify(value, null, 2),
        kind: `object (${keys.length} ${keys.length === 1 ? "key" : "keys"})`,
        isMultiline: true,
        isEmptyString: false,
      };
    } catch {
      return {
        preview: "{Object}",
        full: String(value),
        kind: "object",
        isMultiline: false,
        isEmptyString: false,
      };
    }
  }

  return {
    preview: String(value),
    full: String(value),
    kind: typeof value,
    isMultiline: false,
    isEmptyString: false,
  };
}

/** Strict JSON value equality that never conflates false==0 or true==1. */
export function strictValueEqual(a: unknown, b: unknown): boolean {
  if (a === null || b === null) {
    return a === b;
  }
  if (a === undefined || b === undefined) {
    return a === b;
  }
  if (typeof a !== typeof b) {
    return false;
  }
  if (Array.isArray(a) || Array.isArray(b)) {
    if (!Array.isArray(a) || !Array.isArray(b) || a.length !== b.length) {
      return false;
    }
    return a.every((item, idx) => strictValueEqual(item, b[idx]));
  }
  if (typeof a === "object" && typeof b === "object") {
    const objA = a as Record<string, unknown>;
    const objB = b as Record<string, unknown>;
    const keysA = Object.keys(objA);
    const keysB = Object.keys(objB);
    if (keysA.length !== keysB.length) {
      return false;
    }
    return keysA.every(
      (k) => Object.prototype.hasOwnProperty.call(objB, k) && strictValueEqual(objA[k], objB[k])
    );
  }
  return Object.is(a, b) || a === b;
}

export function utf8ByteLength(text: string): number {
  if (typeof TextEncoder !== "undefined") {
    return new TextEncoder().encode(text).length;
  }
  return unescape(encodeURIComponent(text)).length;
}
