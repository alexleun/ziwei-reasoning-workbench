"""Deterministic chart-fact query and pluggable fact-provider registry."""
from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any

from scripts.inference.schema import fact_domain
from zwds.chart import BRANCHES, MAIN_STARS, SHENSHA_NAMES

BR = {branch: idx for idx, branch in enumerate(BRANCHES)}
MAIN_SET = set(MAIN_STARS)
RELATION_NAMES = {"opposite", "trines", "neighbors", "sanfang_sizheng"}
SIHUA_TYPES = {"化祿", "化權", "化科", "化忌"}


class FactError(RuntimeError):
    """Base error for chart fact queries."""


class UnknownFactPathError(FactError):
    """Raised when a fact path is malformed or refers to an unknown fact domain/path."""


@dataclass
class FactResult:
    value: Any = None
    found: bool = False
    reason: str | None = None
    borrowed_from: list[str] = field(default_factory=list)
    available: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "value": self.value,
            "found": self.found,
            "reason": self.reason,
            "borrowed_from": list(self.borrowed_from),
            "available": self.available,
        }


class FactProvider:
    """Base interface for a fact-domain provider."""

    domain: str = ""

    def resolve(self, fact_path: str, chart: dict[str, Any], scope: str = "natal") -> FactResult:
        raise NotImplementedError


def _missing(reason: str) -> FactResult:
    return FactResult(value=None, found=False, reason=reason, available=True)


def _unavailable(domain: str) -> FactResult:
    return FactResult(
        value=None,
        found=False,
        reason=f"missing_fact_provider: {domain}",
        available=False,
    )


def _relations_for(chart: dict[str, Any], branch: str) -> dict[str, Any]:
    relations = chart.get("relations")
    if isinstance(relations, dict) and branch in relations:
        return relations[branch]
    idx = BR[branch]
    t1 = BRANCHES[(idx - 4) % 12]
    t2 = BRANCHES[(idx + 4) % 12]
    return {
        "opposite": BRANCHES[(idx + 6) % 12],
        "trines": [t1, t2],
        "neighbors": [BRANCHES[(idx - 1) % 12], BRANCHES[(idx + 1) % 12]],
        "sanfang_sizheng": [branch, t1, t2, BRANCHES[(idx + 6) % 12]],
    }


class ChartFactProvider(FactProvider):
    domain = "chart"

    def _layer_context(self, chart: dict[str, Any], scope: str) -> tuple[bool, dict[str, Any]]:
        if scope in {"natal", "pan_variant"}:
            return (
                True,
                {
                    "kind": "natal",
                    "palaces": chart.get("palaces") or [],
                    "ming_branch": chart.get("ming_branch"),
                    "sihua": chart.get("sihua") or {},
                    "liu_yao": {},
                },
            )
        layers = chart.get("layers")
        if not isinstance(layers, dict) or not isinstance(layers.get(scope), dict):
            return False, {}
        layer = layers[scope]
        return (
            True,
            {
                "kind": scope,
                "palaces": layer.get("palaces") or [],
                "ming_branch": layer.get("ming_branch"),
                "sihua": layer.get("sihua") or {},
                "liu_yao": layer.get("liu_yao") or {},
                "layer": layer,
            },
        )

    @staticmethod
    def _layer_available(chart: dict[str, Any], scope: str) -> bool:
        if scope in {"natal", "pan_variant"}:
            return True
        layers = chart.get("layers")
        return isinstance(layers, dict) and isinstance(layers.get(scope), dict)

    @staticmethod
    def _star_names(palace: dict[str, Any], *, include_shensha: bool = False) -> list[str]:
        stars = palace.get("stars") or []
        names: list[str] = []
        for star in stars:
            if isinstance(star, dict):
                name = star.get("name")
                category = star.get("category")
                if not isinstance(name, str):
                    continue
                if not include_shensha and category == "神煞":
                    continue
            else:
                name = str(star)
                if not include_shensha and name in SHENSHA_NAMES:
                    continue
            if name not in names:
                names.append(name)
        return sorted(names)

    @staticmethod
    def _palaces_by_name(layer_ctx: dict[str, Any]) -> dict[str, dict[str, Any]]:
        return {
            str(p.get("palace")): p
            for p in (layer_ctx.get("palaces") or [])
            if isinstance(p, dict)
        }

    @staticmethod
    def _palaces_by_branch(layer_ctx: dict[str, Any]) -> dict[str, dict[str, Any]]:
        return {
            str(p.get("branch")): p
            for p in (layer_ctx.get("palaces") or [])
            if isinstance(p, dict) and p.get("branch")
        }

    def _visible_stars_for_branches(
        self,
        chart: dict[str, Any],
        layer_ctx: dict[str, Any],
        branches: list[str],
    ) -> FactResult:
        by_branch = self._palaces_by_branch(layer_ctx)
        star_names: set[str] = set()
        borrowed_from: set[str] = set()
        for branch in branches:
            current = by_branch.get(branch)
            if not current:
                continue
            direct = self._star_names(current)
            star_names.update(direct)
            if not (set(direct) & MAIN_SET):
                opposite_branch = _relations_for(chart, branch).get("opposite")
                if isinstance(opposite_branch, str):
                    opposite = by_branch.get(opposite_branch)
                    if opposite:
                        borrowed = self._star_names(opposite)
                        star_names.update(borrowed)
                        if borrowed:
                            borrowed_from.add(opposite_branch)
        return FactResult(
            value=sorted(star_names),
            found=True,
            borrowed_from=sorted(borrowed_from),
        )

    @staticmethod
    def _relation_branches(
        chart: dict[str, Any], branch: str, relation: str
    ) -> list[str]:
        relations = _relations_for(chart, branch)
        if relation == "opposite":
            return [relations["opposite"]]
        if relation == "trines":
            return list(relations["trines"])
        if relation == "neighbors":
            return list(relations["neighbors"])
        if relation == "sanfang_sizheng":
            return list(relations["trines"]) + [relations["opposite"]]
        raise UnknownFactPathError(f"Unknown relation: {relation}")

    def _visible_stars(
        self, chart: dict[str, Any], layer_ctx: dict[str, Any], palace: dict[str, Any]
    ) -> FactResult:
        target_branch = palace.get("branch")
        if not isinstance(target_branch, str) or target_branch not in BR:
            return _missing("missing_fact: palace branch unavailable")
        relations = _relations_for(chart, target_branch)
        return self._visible_stars_for_branches(
            chart, layer_ctx, list(relations["sanfang_sizheng"])
        )

    def _resolve_palace(
        self, chart: dict[str, Any], scope: str, parts: list[str]
    ) -> FactResult:
        if len(parts) < 3:
            raise UnknownFactPathError(f"Unknown fact path: palace.{'.'.join(parts)}")
        palace_name, field = parts[1], parts[2]
        available, layer_ctx = self._layer_context(chart, scope)
        if not available:
            return _missing(f"layer_not_available: {scope}")
        palaces = self._palaces_by_name(layer_ctx)
        if palace_name not in palaces:
            raise UnknownFactPathError(f"Unknown palace in fact path: {palace_name}")
        palace = palaces[palace_name]
        if field in {"branch", "stem"}:
            value = palace.get(field)
            if value is None:
                return _missing(f"missing_fact: palace.{palace_name}.{field}")
            return FactResult(value=value, found=True)
        if field in {"stars", "main_stars"}:
            names = self._star_names(palace)
            if field == "main_stars":
                names = [n for n in names if n in MAIN_SET]
            return FactResult(value=names, found=True)
        if field in {"visible_stars", "visible_main_stars"}:
            result = self._visible_stars(chart, layer_ctx, palace)
            if result.found and field == "visible_main_stars":
                result.value = [n for n in result.value if n in MAIN_SET]
            return result
        if field in {"relation_visible_stars", "relation_visible_main_stars"}:
            if len(parts) != 4 or parts[3] not in RELATION_NAMES:
                raise UnknownFactPathError(
                    f"Unknown fact path: palace.{'.'.join(parts)}"
                )
            branch = palace.get("branch")
            if not isinstance(branch, str) or branch not in BR:
                return _missing("missing_fact: palace branch unavailable")
            branches = self._relation_branches(chart, branch, parts[3])
            result = self._visible_stars_for_branches(chart, layer_ctx, branches)
            if result.found and field == "relation_visible_main_stars":
                result.value = [n for n in result.value if n in MAIN_SET]
            return result
        if field in {"relation_stars", "relation_main_stars"}:
            if len(parts) != 4 or parts[3] not in RELATION_NAMES:
                raise UnknownFactPathError(
                    f"Unknown fact path: palace.{'.'.join(parts)}"
                )
            branch = palace.get("branch")
            if not isinstance(branch, str) or branch not in BR:
                return _missing("missing_fact: palace branch unavailable")
            branches = self._relation_branches(chart, branch, parts[3])
            by_branch = self._palaces_by_branch(layer_ctx)
            names: set[str] = set()
            for rel_branch in branches:
                current = by_branch.get(rel_branch)
                if not current:
                    continue
                direct = self._star_names(current)
                if field == "relation_main_stars":
                    direct = [n for n in direct if n in MAIN_SET]
                names.update(direct)
            return FactResult(value=sorted(names), found=True, borrowed_from=[])
        if field == "is_ming":
            return FactResult(value=bool(palace.get("is_ming", False)), found=True)
        if field == "is_shen":
            return FactResult(value=bool(palace.get("is_shen", False)), found=True)
        if field == "brightness":
            if len(parts) != 4 or not parts[3]:
                raise UnknownFactPathError(
                    f"Unknown fact path: palace.{'.'.join(parts)}"
                )
            star_name = parts[3]
            if layer_ctx["kind"] not in {"natal"}:
                if scope == "pan_variant":
                    pass
                else:
                    return _missing(f"fact_unavailable_for_scope: brightness in {scope}")
            for star in palace.get("stars") or []:
                if isinstance(star, dict) and star.get("name") == star_name:
                    brightness = star.get("brightness")
                    if brightness is None:
                        return _missing(
                            f"missing_fact: palace.{palace_name}.brightness.{star_name}"
                        )
                    return FactResult(value=brightness, found=True)
            return _missing(f"missing_fact: palace.{palace_name}.brightness.{star_name}")
        if field == "direct_sihua":
            if len(parts) != 4 or parts[3] not in SIHUA_TYPES:
                raise UnknownFactPathError(f"Unknown fact path: palace.{'.'.join(parts)}")
            mapping = layer_ctx.get("sihua") or {}
            star = mapping.get(parts[3])
            if not isinstance(star, str) or not star:
                return _missing(f"missing_fact: palace.{palace_name}.direct_sihua.{parts[3]}")
            direct = self._star_names(palace)
            matched = [star] if star in direct else []
            return FactResult(value=matched, found=True)

        if field == "visible_sihua":
            if len(parts) != 4 or parts[3] not in SIHUA_TYPES:
                raise UnknownFactPathError(f"Unknown fact path: palace.{'.'.join(parts)}")
            mapping = layer_ctx.get("sihua") or {}
            star = mapping.get(parts[3])
            if not isinstance(star, str) or not star:
                return _missing(f"missing_fact: palace.{palace_name}.visible_sihua.{parts[3]}")
            stars_result = self._visible_stars(chart, layer_ctx, palace)
            if not stars_result.found:
                return stars_result
            matched = [star] if star in (stars_result.value or []) else []
            return FactResult(
                value=matched, found=True, borrowed_from=list(stars_result.borrowed_from)
            )
        if field == "relation_visible_sihua":
            if (
                len(parts) != 5
                or parts[3] not in RELATION_NAMES
                or parts[4] not in SIHUA_TYPES
            ):
                raise UnknownFactPathError(f"Unknown fact path: palace.{'.'.join(parts)}")
            branch = palace.get("branch")
            if not isinstance(branch, str) or branch not in BR:
                return _missing("missing_fact: palace branch unavailable")
            mapping = layer_ctx.get("sihua") or {}
            star = mapping.get(parts[4])
            if not isinstance(star, str) or not star:
                return _missing(f"missing_fact: palace.{palace_name}.relation_visible_sihua.{parts[3]}.{parts[4]}")
            branches = self._relation_branches(chart, branch, parts[3])
            stars_result = self._visible_stars_for_branches(chart, layer_ctx, branches)
            if not stars_result.found:
                return stars_result
            matched = [star] if star in (stars_result.value or []) else []
            return FactResult(
                value=matched, found=True, borrowed_from=list(stars_result.borrowed_from)
            )
        if field == "relations":
            if len(parts) != 4:
                raise UnknownFactPathError(f"Unknown fact path: palace.{'.'.join(parts)}")
            sub = parts[3]
            branch = palace.get("branch")
            if not isinstance(branch, str) or branch not in BR:
                return _missing("missing_fact: palace branch unavailable")
            relations = _relations_for(chart, branch)
            if sub not in relations:
                raise UnknownFactPathError(
                    f"Unknown fact path: palace.{'.'.join(parts)}"
                )
            value = relations[sub]
            if isinstance(value, list):
                value = list(value)
            return FactResult(value=value, found=True)
        raise UnknownFactPathError(f"Unknown fact path: palace.{'.'.join(parts)}")

    def _resolve_layer(
        self, chart: dict[str, Any], scope: str, parts: list[str]
    ) -> FactResult:
        if len(parts) < 2:
            raise UnknownFactPathError(f"Unknown fact path: layer.{'.'.join(parts)}")
        field = parts[1]
        if field == "available":
            return FactResult(value=self._layer_available(chart, scope), found=True)
        known_fields = {"ming_branch", "ming_stem", "sihua", "liu_yao"}
        if field not in known_fields:
            raise UnknownFactPathError(f"Unknown fact path: layer.{'.'.join(parts)}")
        available, layer_ctx = self._layer_context(chart, scope)
        if not available:
            return _missing(f"layer_not_available: {scope}")
        if field == "ming_branch":
            value = layer_ctx.get("ming_branch")
            if value is None:
                return _missing(f"missing_fact: layer.{scope}.ming_branch")
            return FactResult(value=value, found=True)
        if field == "ming_stem":
            layer = layer_ctx.get("layer") or {}
            value = layer.get("stem")
            if value is None:
                for palace in layer_ctx.get("palaces") or []:
                    if palace.get("is_ming"):
                        value = palace.get("stem")
                        break
            if value is None:
                return _missing(f"missing_fact: layer.{scope}.ming_stem")
            return FactResult(value=value, found=True)
        if field == "sihua":
            mapping = layer_ctx.get("sihua") or {}
            if len(parts) == 2:
                return FactResult(value=dict(mapping), found=True)
            if len(parts) != 3:
                raise UnknownFactPathError(f"Unknown fact path: layer.{'.'.join(parts)}")
            key = parts[2]
            if key not in {"化祿", "化權", "化科", "化忌"}:
                raise UnknownFactPathError(f"Unknown fact path: layer.{'.'.join(parts)}")
            if key not in mapping:
                return _missing(f"missing_fact: layer.{scope}.sihua.{key}")
            return FactResult(value=mapping[key], found=True)
        mapping = layer_ctx.get("liu_yao") or {}
        if len(parts) == 2:
            if not mapping:
                return _missing(f"missing_fact: layer.{scope}.liu_yao")
            return FactResult(value=dict(mapping), found=True)
        if len(parts) != 3:
            raise UnknownFactPathError(f"Unknown fact path: layer.{'.'.join(parts)}")
        key = parts[2]
        if key not in mapping:
            if not mapping:
                return _missing(f"missing_fact: layer.{scope}.liu_yao.{key}")
            raise UnknownFactPathError(f"Unknown fact path: layer.{'.'.join(parts)}")
        return FactResult(value=mapping[key], found=True)

    def _resolve_pan(self, chart: dict[str, Any], parts: list[str]) -> FactResult:
        if len(parts) != 2:
            raise UnknownFactPathError(f"Unknown fact path: pan.{'.'.join(parts)}")
        field = parts[1]
        metadata = chart.get("pan_metadata") if isinstance(chart.get("pan_metadata"), dict) else {}
        pan_type = chart.get("pan_type") or metadata.get("type")
        base_ming = metadata.get("base_ming_branch") or metadata.get("changed_ming_from")
        target = metadata.get("target_branch") or metadata.get("changed_ming_to")
        shen_branch = chart.get("shen_branch")
        if field == "type":
            if pan_type is None:
                return _missing("missing_fact: pan.type")
            return FactResult(value=pan_type, found=True)
        if field == "base_ming_branch":
            if base_ming is None:
                return _missing("missing_fact: pan.base_ming_branch")
            return FactResult(value=base_ming, found=True)
        if field == "target_branch":
            if target is None:
                return _missing("missing_fact: pan.target_branch")
            return FactResult(value=target, found=True)
        if field == "changed_palace":
            return FactResult(value=metadata.get("changed_palace"), found=True)
        if field == "same_ming_shen":
            if base_ming is None or shen_branch is None:
                return _missing("missing_fact: pan.same_ming_shen")
            return FactResult(value=base_ming == shen_branch, found=True)
        if field == "same_shen_fude":
            if not (isinstance(base_ming, str) and base_ming in BR and isinstance(shen_branch, str) and shen_branch in BR):
                return _missing("missing_fact: pan.same_shen_fude")
            base_fude = BRANCHES[(BR[base_ming] + 2) % 12]
            return FactResult(value=shen_branch == base_fude, found=True)
        raise UnknownFactPathError(f"Unknown fact path: pan.{'.'.join(parts)}")

    def resolve(self, fact_path: str, chart: dict[str, Any], scope: str = "natal") -> FactResult:
        if not isinstance(chart, dict) or "palaces" not in chart:
            raise FactError("Invalid chart mapping passed to fact provider")
        parts = fact_path.split(".")
        prefix = parts[0]
        if prefix == "context":
            if fact_path == "context.layer":
                return FactResult(value=scope, found=True)
            raise UnknownFactPathError(f"Unknown fact path: {fact_path}")
        if prefix == "layer":
            return self._resolve_layer(chart, scope, parts)
        if prefix == "palace":
            return self._resolve_palace(chart, scope, parts)
        if prefix == "pan":
            return self._resolve_pan(chart, parts)
        if prefix == "sihua":
            if len(parts) != 2 or parts[1] not in {"化祿", "化權", "化科", "化忌"}:
                raise UnknownFactPathError(f"Unknown fact path: {fact_path}")
            available, layer_ctx = self._layer_context(chart, scope)
            if not available:
                return _missing(f"layer_not_available: {scope}")
            mapping = layer_ctx.get("sihua") or {}
            if parts[1] not in mapping:
                return _missing(f"missing_fact: {fact_path}")
            return FactResult(value=mapping[parts[1]], found=True)
        raise UnknownFactPathError(f"Unknown fact path: {fact_path}")


class ObservationFactProvider(FactProvider):
    domain = "observation"

    def resolve(self, fact_path: str, chart: dict[str, Any], scope: str = "natal") -> FactResult:
        parts = fact_path.split(".")
        if len(parts) != 2 or not parts[1]:
            raise UnknownFactPathError(f"Unknown fact path: {fact_path}")
        from scripts.kb.physiognomy import load_observation_schema

        schema = load_observation_schema()
        fields = schema.get("fields") or {}
        field = parts[1]
        if field not in fields:
            raise UnknownFactPathError(f"Unknown observation fact: {fact_path}")
        observations = chart.get("observations") if isinstance(chart, dict) else None
        if not isinstance(observations, dict):
            return FactResult(
                value=None,
                found=False,
                reason=f"missing_observation_facts: {fact_path}",
                available=True,
            )
        if field not in observations:
            return FactResult(
                value=None,
                found=False,
                reason=f"missing_observation_fact: {fact_path}",
                available=True,
            )
        return FactResult(value=copy.deepcopy(observations[field]), found=True)


_DEFAULT_PROVIDERS: dict[str, FactProvider] = {
    "chart": ChartFactProvider(),
    "observation": ObservationFactProvider(),
}
_REGISTERED_PROVIDERS: dict[str, FactProvider] = {}


def get_fact_providers() -> dict[str, FactProvider]:
    providers = dict(_DEFAULT_PROVIDERS)
    providers.update(_REGISTERED_PROVIDERS)
    return providers


def register_fact_provider(domain: str, provider: FactProvider) -> None:
    if not isinstance(domain, str) or not domain.strip():
        raise ValueError("fact domain must be a non-empty string")
    if not hasattr(provider, "resolve"):
        raise TypeError("fact provider must expose resolve(fact_path, chart, scope)")
    _REGISTERED_PROVIDERS[domain] = provider


def reset_fact_providers() -> None:
    _REGISTERED_PROVIDERS.clear()


def resolve_fact(
    chart: dict[str, Any],
    fact_path: str,
    scope: str = "natal",
    *,
    providers: dict[str, FactProvider] | None = None,
) -> FactResult:
    if not isinstance(fact_path, str) or not fact_path:
        raise UnknownFactPathError(f"Invalid fact path: {fact_path!r}")
    domain = fact_domain(fact_path)
    if domain is None:
        raise UnknownFactPathError(f"Unknown fact domain or path: {fact_path!r}")
    provider_map = providers if providers is not None else get_fact_providers()
    provider = provider_map.get(domain)
    if provider is None:
        return _unavailable(domain)
    return provider.resolve(fact_path, chart, scope)
