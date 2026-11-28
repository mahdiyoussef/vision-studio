export function InspectionExample() {
  return (
    <figure className="inspection-example">
      <div className="inspection-image">
        <img src="/inspection-bench.webp" alt="Two machined components on a graphite inspection bench" width="1080" height="720" />
        <span className="inspection-target inspection-target-main" aria-hidden="true"><span>Housing</span></span>
        <span className="inspection-target inspection-target-detail" aria-hidden="true"><span>Spacer</span></span>
      </div>
      <figcaption>
        <span>Example frame</span>
        <span>Object detection</span>
      </figcaption>
    </figure>
  );
}
