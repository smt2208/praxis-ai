export function BrandMark({ alt = '' }) {
  return <img className="brand-mark" src="/logo.svg" alt={alt} />;
}

export function Brand() {
  return (
    <span className="brand">
      <BrandMark />
      Praxis
    </span>
  );
}
