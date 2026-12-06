"""Check the mounted identity independently of a stale progress snapshot."""
import re


def validate_identity(proof, actual, recorded_inputs, expected_inputs, complete):
    allowed = proof.get('base_verified_identities', [])
    if (not isinstance(allowed,list) or not allowed
            or any(not isinstance(v,str) or not re.fullmatch('[0-9a-f]{64}',v) for v in allowed)
            or actual.get('target') != proof['base_target']
            or actual.get('source') not in allowed
            or recorded_inputs != expected_inputs or not complete):
        raise ValueError('Mounted base identity, completion or stage inputs differ from verified Git proof')
    return actual['source']
