import { useEffect, useState } from "react";

export const REFRESH_MS = 1000;

/** Load data once, or keep it fresh by loading it again a second after each
 * answer, so a slow backend never has more than one of these loads waiting. */
export function useData<T>(load: () => Promise<T>, refresh: boolean) {
  const [data, setData] = useState<T>();
  const [failed, setFailed] = useState(false);
  const [error, setError] = useState<unknown>();

  useEffect(() => {
    let active = true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const fetchData = () => {
      void load()
        .then(
          (value) => {
            if (active) {
              setData(value);
              setFailed(false);
              setError(undefined);
            }
          },
          (reason: unknown) => {
            if (active) {
              setFailed(true);
              setError(reason);
            }
          },
        )
        .finally(() => {
          if (active && refresh) timer = setTimeout(fetchData, REFRESH_MS);
        });
    };
    fetchData();
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [load, refresh]);

  return { data, failed, error, setData };
}
