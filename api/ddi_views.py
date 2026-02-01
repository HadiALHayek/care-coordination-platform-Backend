from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated

from .ddi_serializers import DDIInteractionsRequestSerializer
from rest_framework.permissions import AllowAny



from .ddi_engine.engine import (
    get_interactions_onco_other,
    CANCER_TYPES,
    CHRONIC_DISEASES,
    NONCHRONIC_CATEGORIES,
    SEV_ORDER,
)



SEV_RANK = SEV_ORDER  # alias


def _hit_to_dict(hit, translate_ar: bool = False):
    """Convert engine Hit -> JSON-serializable dict.

    Notes:
    - By default we return English in `mechanism`/`recommendation`.
    - If translate_ar=True, we *also* return Arabic fields and set
      `mechanism`/`recommendation` to Arabic for convenience.
    """
    mechanism_en = getattr(hit, "mechanism", "") or ""
    recommendation_en = getattr(hit, "recommendation", "") or ""
    mechanism_ar = getattr(hit, "mechanism_ar", "") or ""
    recommendation_ar = getattr(hit, "recommendation_ar", "") or ""

    d = {
        "onco": getattr(hit, "onco", ""),
        "other": getattr(hit, "other", ""),
        "severity": getattr(hit, "severity", ""),
        "mechanism": mechanism_en,
        "recommendation": recommendation_en,
        "mechanism_en": mechanism_en,
        "recommendation_en": recommendation_en,
        "mechanism_ar": mechanism_ar,
        "recommendation_ar": recommendation_ar,
    }

    if translate_ar:
        if mechanism_ar:
            d["mechanism"] = mechanism_ar
        if recommendation_ar:
            d["recommendation"] = recommendation_ar

    return d
class DDICatalogView(APIView):
    """Return the lists used by the UI to render selectable options."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        other_chronic_all = sorted({d for cat in CHRONIC_DISEASES.values() for d in cat})
        other_nonchronic_all = sorted({d for cat in NONCHRONIC_CATEGORIES.values() for d in cat})

        return Response(
            {
                "cancer_types": CANCER_TYPES,
                "chronic_diseases": CHRONIC_DISEASES,
                "nonchronic_categories": NONCHRONIC_CATEGORIES,
                "onco_drugs": sorted({d for meds in CANCER_TYPES.values() for d in meds}),
                "other_drugs_chronic": other_chronic_all,
                "other_drugs_nonchronic": other_nonchronic_all,
                "min_severity_options": [
                    "Info",
                    "Monitor",
                    "Modify/Monitor",
                    "Avoid",
                    "Contraindicated",
                ],
            }
        )


class DDIInteractionsView(APIView):
    """Compute interactions for a set of onco drugs vs selected other drugs."""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = DDIInteractionsRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        # Normalize inputs to avoid accidental case/space mismatches.
        def norm(x: str) -> str:
            return (x or "").strip().lower()

        onco_drugs = [norm(d) for d in data["onco_drugs"]]
        chronic_sel = [norm(d) for d in (data.get("other_drugs_chronic_selected") or [])]
        nonchronic_sel = [norm(d) for d in (data.get("other_drugs_nonchronic_selected") or [])]

        allowed_onco = {norm(d) for meds in CANCER_TYPES.values() for d in meds}
        allowed_other_chronic = {norm(d) for meds in CHRONIC_DISEASES.values() for d in meds}
        allowed_other_nonchronic = {norm(d) for meds in NONCHRONIC_CATEGORIES.values() for d in meds}

        invalid_onco = sorted({d for d in onco_drugs if d not in allowed_onco})
        if invalid_onco:
            return Response(
                {
                    "error": "Unknown oncology drug(s)",
                    "invalid_count": len(invalid_onco),
                    "sample": invalid_onco[:5],
                },
                status=400,
            )

        invalid_chronic = sorted({d for d in chronic_sel if d not in allowed_other_chronic})
        invalid_nonchronic = sorted({d for d in nonchronic_sel if d not in allowed_other_nonchronic})
        if invalid_chronic or invalid_nonchronic:
            return Response(
                {
                    "error": "Unknown other drug(s)",
                    "invalid_chronic": invalid_chronic,
                    "invalid_nonchronic": invalid_nonchronic,
                },
                status=400,
            )

        others = sorted(set(chronic_sel) | set(nonchronic_sel))
        if not others:
            return Response({"count": 0, "results": []})

        hits = get_interactions_onco_other(onco_drugs, others)
        out = [_hit_to_dict(h, translate_ar=bool(data.get("translate_ar", False))) for h in hits]

        min_sev = data.get("min_severity")
        if min_sev:
            min_rank = SEV_RANK.get(min_sev, 0)
            out = [x for x in out if SEV_RANK.get(x.get("severity", ""), -1) >= min_rank]

        out.sort(key=lambda x: SEV_RANK.get(x.get("severity", ""), 0), reverse=True)
        return Response({"count": len(out), "results": out})
    

class DDIHealthView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        return Response({"status": "ok"})
