export interface DatasetIdentity {
  provider_id: string;
  provider_symbol: string;
  adjustment_mode: string;
  session_policy: string;
  aggregation_version: string;
  dataset_revision: number;
  action_basis_revision: number;
  price_basis_status: 'verified' | 'incomplete' | 'pending';
}

const policyFields = ['provider_id', 'provider_symbol', 'adjustment_mode', 'session_policy', 'aggregation_version'] as const;

export function isDatasetIdentity<T>(value: T): value is T & DatasetIdentity {
  if (!value || typeof value !== 'object') return false;
  const record = value as Partial<DatasetIdentity>;
  return policyFields.every((field) => typeof record[field] === 'string' && Boolean(record[field]))
    && [record.dataset_revision, record.action_basis_revision].every((revision) =>
      typeof revision === 'number' && Number.isSafeInteger(revision) && revision >= 0)
    && ['verified', 'incomplete', 'pending'].includes(record.price_basis_status ?? '');
}

export function samePolicy(left: DatasetIdentity, right: DatasetIdentity): boolean {
  return policyFields.every((field) => left[field] === right[field]);
}

/** Timeframes can have different aggregation versions while sharing the same price basis. */
export function samePriceBasis(left: DatasetIdentity, right: DatasetIdentity): boolean {
  return left.provider_id === right.provider_id && left.provider_symbol === right.provider_symbol
    && left.adjustment_mode === right.adjustment_mode && left.session_policy === right.session_policy
    && left.action_basis_revision === right.action_basis_revision
    && left.price_basis_status !== 'pending' && left.price_basis_status === right.price_basis_status;
}

export function sameDataset(value: unknown, expected: DatasetIdentity): boolean {
  return isDatasetIdentity(value) && value.price_basis_status !== 'pending'
    && samePolicy(value, expected) && value.price_basis_status === expected.price_basis_status
    && value.action_basis_revision === expected.action_basis_revision
    && value.dataset_revision === expected.dataset_revision;
}
