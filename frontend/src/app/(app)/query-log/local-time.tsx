"use client";

import { useEffect, useState } from "react";

const SHORT: Intl.DateTimeFormatOptions = {
  day: "numeric",
  month: "short",
  hour: "2-digit",
  minute: "2-digit",
};

const FULL: Intl.DateTimeFormatOptions = {
  dateStyle: "full",
  timeStyle: "short",
};

const LOCAL_SHORT = new Intl.DateTimeFormat("en-GB", SHORT);
const LOCAL_FULL = new Intl.DateTimeFormat("en-GB", FULL);
const UTC_SHORT = new Intl.DateTimeFormat("en-GB", {
  ...SHORT,
  timeZone: "UTC",
});
const UTC_FULL = new Intl.DateTimeFormat("en-GB", {
  ...FULL,
  timeZone: "UTC",
});

function labels(
  iso: string,
  short: Intl.DateTimeFormat,
  full: Intl.DateTimeFormat,
) {
  const date = new Date(iso);
  return { short: short.format(date), full: full.format(date) };
}

export function LocalTime({
  iso,
  full = false,
  className,
}: {
  iso: string;
  full?: boolean;
  className?: string;
}) {
  const [label, setLabel] = useState(() => labels(iso, UTC_SHORT, UTC_FULL));

  useEffect(() => {
    // The server cannot know the browser's timezone; paint UTC, then switch.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setLabel(labels(iso, LOCAL_SHORT, LOCAL_FULL));
  }, [iso]);

  return (
    <time dateTime={iso} title={label.full} className={className}>
      {full ? label.full : label.short}
    </time>
  );
}