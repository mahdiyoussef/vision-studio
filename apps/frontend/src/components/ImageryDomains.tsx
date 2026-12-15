import { Satellite, Stethoscope } from 'lucide-react';

export function ImageryDomains() {
  return (
    <ul className="imagery-domains" aria-label="Imagery domains">
      <li><Stethoscope size={22} aria-hidden="true" /><div><strong>Medical imagery</strong><p>Label regions in image datasets for research.</p></div></li>
      <li><Satellite size={22} aria-hidden="true" /><div><strong>Satellite imagery</strong><p>Label map features and review georeferenced imagery.</p></div></li>
    </ul>
  );
}
