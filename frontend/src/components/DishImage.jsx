import React, { useEffect, useRef, useState } from 'react';

const FALLBACK_IMAGE = '/images/dishes/placeholder.svg';

/**
 * Reusable dish photograph component with:
 * - Lazy loading (`loading="lazy"`, `decoding="async"`)
 * - Animated loading placeholder (auto-cleared immediately for cached images)
 * - Automatic fallback to branded placeholder SVG on load error (never broken icons)
 * - Consistent `object-cover` framing and rounded corners
 */
export default function DishImage({
  src,
  alt = 'Dish image',
  className = 'h-40 w-full rounded-xl',
  imgClassName = '',
  children,
}) {
  const initialSrc = src || FALLBACK_IMAGE;
  const imgRef = useRef(null);
  const [imgSrc, setImgSrc] = useState(initialSrc);
  const [loaded, setLoaded] = useState(initialSrc === FALLBACK_IMAGE);

  useEffect(() => {
    const next = src || FALLBACK_IMAGE;
    setImgSrc(next);
    if (next === FALLBACK_IMAGE) {
      setLoaded(true);
      return;
    }
    const el = imgRef.current;
    if (el && el.complete) {
      if (el.naturalWidth > 0) {
        setLoaded(true);
      } else {
        setImgSrc(FALLBACK_IMAGE);
        setLoaded(true);
      }
    } else {
      setLoaded(false);
    }
  }, [src]);

  const handleError = () => {
    if (imgSrc !== FALLBACK_IMAGE) {
      setImgSrc(FALLBACK_IMAGE);
    }
    setLoaded(true);
  };

  return (
    <div className={`relative overflow-hidden bg-cream-200 ${className}`}>
      {!loaded && (
        <div
          aria-hidden="true"
          className="absolute inset-0 animate-pulse bg-gradient-to-r from-cream-200 via-cream-100 to-cream-200"
        />
      )}
      <img
        ref={imgRef}
        src={imgSrc}
        alt={alt}
        loading="lazy"
        decoding="async"
        onLoad={() => setLoaded(true)}
        onError={handleError}
        className={`h-full w-full object-cover transition-transform duration-300 ${imgClassName}`}
      />
      {children}
    </div>
  );
}
