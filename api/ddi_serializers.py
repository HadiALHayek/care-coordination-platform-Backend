from rest_framework import serializers


class DDIInteractionsRequestSerializer(serializers.Serializer):
    """Request payload for drug-drug interaction checks.

    Notes:
    - All drug identifiers are expected to be the internal keys returned by /api/ddi/catalog/.
    - onco_drugs must be a non-empty list.
    """

    onco_drugs = serializers.ListField(
        child=serializers.CharField(),
        allow_empty=False,
    )

    other_drugs_chronic_selected = serializers.ListField(
        child=serializers.CharField(),
        required=False,
        allow_empty=True,
    )

    other_drugs_nonchronic_selected = serializers.ListField(
        child=serializers.CharField(),
        required=False,
        allow_empty=True,
    )

    min_severity = serializers.ChoiceField(
        choices=["Info", "Monitor", "Modify/Monitor", "Avoid", "Contraindicated"],
        required=False,
        allow_null=True,
    )

    translate_ar = serializers.BooleanField(required=False, default=False)
