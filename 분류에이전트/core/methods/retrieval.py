# 분류 에이전트의 후보 비교 알고리즘을 구현한다.
# 분류표 경로·분류코드와 상품 입력을 읽어 AI에 제시할 후보와 최종 분류표 행을 내놓는다.
"""Semantic category routing and selection backed by registered catalog rows."""
from collections import Counter, defaultdict
import csv
from dataclasses import dataclass
from math import log
from pathlib import Path
import re
from unicodedata import normalize

from core.methods.category_tree import Decision, SelectionError, catalog_paths


# 전체 후보 제시 기준 256개, 가지 축소 기준 128개, 전체 검색 보완 후보 상한 24개이다.
FULL_CATALOG_LIMIT = 256
BRANCH_LIMIT = 128
GLOBAL_CANDIDATE_LIMIT = 24


# 같은 상품 종류를 뜻하는 표현을 묶어 표기가 달라도 낱말 일치에 반영한다.
ALIASES = (
    ("mtb", "산악자전거"),
    ("노트북", "랩탑", "laptop"),
    ("제습기", "dehumidifier"),
    ("진공청소기", "vacuum"),
    ("텀블러", "보온병"),
    ("이어폰", "이어버드", "earbuds"),
    ("찬통", "반찬통", "보관용기", "밀폐용기", "밀폐용품"),
    ("나이프", "주방칼", "칼", "knife"),
)



# Packaging, quantities, shapes and material rarely identify the type of a product.
# 포장 수량·모양은 상품 종류를 가리는 신호에서 제외하고 재질은 별도로 비교한다.
_PACKAGING = frozenset("세트 셋트 set 세트상품 단품 묶음 혼합 구성 포함 종 이상 본입 개입 종입 pcs ea".split())
_SHAPES = frozenset("원형 사각 직사각 직사각형 정사각 정사각형 스퀘어 라운드 양면 다용도".split())
_MATERIALS = {
    "스틸": ("스테인리스", "스테인레스", "스테인렌스", "스텐레스", "스텐리스", "스텐", "스틸", "stainless"),
    "유리": ("유리", "글라스", "glass"),
    "플라스틱": ("플라스틱", "plastic"),
}
# 숫자에 붙은 수량·단위 표기를 지워 상품 종류와 수량의 우연한 일치를 줄인다.
_MEASURE = re.compile(r"\d+(?:종(?:[셋세]트)?|개입|ml|cm|mm|kg|pcs|ea|l|g)(?:[a-z](?![a-z]))?")
# 한글·영문·숫자 외 문자는 낱말 경계로 사용한다.
_SPLIT = re.compile(r"[^a-z0-9가-힣]+")
# 낱말 끝의 세트·셋트 표현을 제거한다.
_SUFFIX = re.compile(r"[셋세]트$")


# 낱말·두 글자 조각·재질을 묶어 후보 비교 알고리즘에 전달하는 불변 자료형이다.
@dataclass(frozen=True)
class Features:
    words: frozenset
    pairs: frozenset
    materials: frozenset


# 상품명이나 분류명을 받아 낱말·두 글자 조각·재질 특징을 반환한다.
def _features(text):
    # 1. 텍스트를 유니코드 NFKC로 표준화하고 대소문자를 통일한다.
    text = normalize("NFKC", text).casefold()
    text = _MEASURE.sub(" ", text)
    terms = {_SUFFIX.sub("", token) for token in _SPLIT.split(text)}
    terms -= _PACKAGING | _SHAPES
    # 2. 재질 표현을 별도 집합으로 옮기고 포장·모양·순수 숫자를 제외한다.
    materials = set()
    for material, spellings in _MATERIALS.items():
        for spelling in spellings:
            if spelling in terms:
                materials.add(material)
                terms.discard(spelling)
    terms = {word for word in terms if word and not word.isdigit()}
    # 3. 동의어 묶음의 대표 표현과 연속 두 글자 조각을 만든다.
    concepts = set()
    for group in ALIASES:
        if any(alias in terms or (len(alias) >= 2 and not alias.isascii()
                                  and any(word.endswith(alias) for word in terms)) for alias in group):
            concepts.add(":" + group[0])
    pairs = {word[index:index+2] for word in terms if not any(char.isdigit() for char in word)
             for index in range(len(word)-1)}
    # 4. 세 특징 집합을 변경할 수 없는 자료형으로 반환한다.
    return Features(frozenset(terms | concepts), frozenset(pairs), frozenset(materials))


# 분류표 항목과 특징 추출 함수를 받아 특징별 IDF 가중치를 반환한다.
def _idf(documents, features):
    # 1. 각 특징이 등장하는 분류표 항목 수를 센다.
    counts = Counter(value for document in documents for value in features(document))
    # 드문 특징일수록 큰 값이 되도록 1 + log((전체 항목 수 + 1) / (등장 항목 수 + 1))을 쓴다.
    return {value: 1 + log((len(documents) + 1) / (count + 1)) for value, count in counts.items()}


# 상품과 분류명 특징 및 IDF를 받아 상품 유사도 점수를 반환한다.
def _score(query, label, word_idf, pair_idf):
    # 1. 공통 낱말과 두 글자 조각의 일치 정도를 구한다.
    shared_words = query.words & label.words
    overlap = sum(word_idf[word] for word in shared_words) / max(sum(word_idf[word] for word in label.words), 1)
    shared_pairs = query.pairs & label.pairs
    # Catalog frequency reduces incidental character matches with many unrelated labels.
    # 2. 자주 등장하는 글자 조각의 영향은 IDF로 낮춘다.
    dice = 2 * sum(pair_idf[pair] for pair in shared_pairs) / max(len(query.pairs) + len(label.pairs), 1)
    concept_hit = any(word.startswith(":") for word in shared_words)
    phrase = any(len(word) >= 2 and not word.startswith(":") and word in source
                 for word in label.words for source in query.words if not source.startswith(":"))
    # 3. 낱말 4, 동의어 3, 부분 문자열 1.5의 비중을 합산한다.
    # 두 글자 조각 점수는 0.40배로 반영하되 1.25를 넘지 않게 한다.
    product_match = 4 * overlap + 3 * concept_hit + min(0.40 * dice, 1.25) + 1.5 * phrase
    # 상품 종류 점수가 1 미만이면 재질 일치만으로 점수를 보강하지 않는다.
    if product_match < 1:
        return product_match
    # 4. 상품 종류가 어느 정도 맞을 때만 재질 일치에 0.40을 더한다.
    return product_match + 0.40 * bool(query.materials & label.materials)


# 분류표 행번호·경로·분류코드·이름 특징을 함께 보관하는 불변 후보 자료형이다.
@dataclass(frozen=True)
class Candidate:
    row: int
    path: tuple
    code: str
    labels: tuple


# 검토 완료 CSV를 읽어 판매처·분류표 해시·상품 입력이 같은 분류코드를 조회한다.
class ReviewedMappings:
    FIELDS = ("mall", "catalog_sha256", "effective_input", "code", "reviewed")

    # 검토 완료 CSV 경로를 받아 재사용 가능한 분류 결과를 조회 사전에 적재한다.
    def __init__(self, filename=None):
        # 1. CSV가 지정된 경우 필수 열부터 확인한다.
        self.entries = {}
        if filename is None:
            return
        with Path(filename).open(encoding="utf-8-sig", newline="") as stream:
            records = csv.DictReader(stream)
            if not set(self.FIELDS).issubset(records.fieldnames or []):
                raise ValueError("검토 완료 CSV 필수 열: " + ", ".join(self.FIELDS))
            # 2. 검토 완료로 표시된 행만 선택하고 필수 값과 64자리 해시를 확인한다.
            for row in records:
                if (row["reviewed"] or "").strip().lower() not in {"true", "yes", "1"}:
                    continue
                mall, digest, code = ((row[col] or "").strip() for col in ("mall", "catalog_sha256", "code"))
                product = row["effective_input"] or ""
                if not all((mall, digest, product, code)) or not re.fullmatch(r"[a-fA-F0-9]{64}", digest):
                    raise ValueError(f"검토 완료 CSV {records.line_num}행의 필수 값 또는 SHA-256이 잘못되었습니다.")
                # 3. 같은 조회 조건에 서로 다른 분류코드가 있으면 적재를 중단한다.
                key = mall.casefold(), digest.casefold(), product
                if key in self.entries and self.entries[key] != code:
                    raise ValueError(f"검토 완료 CSV {records.line_num}행에 상충하는 상품 코드가 있습니다.")
                self.entries[key] = code

    # 판매처·분류표 해시·상품 입력을 받아 검토된 분류코드 또는 None을 반환한다.
    def lookup(self, mall, digest, product):
        # 1. 대소문자를 통일한 조회 키로 검토 결과를 찾는다.
        return self.entries.get((mall.casefold(), digest.casefold(), product))


# 분류표 전체 검색과 가지 탐색의 후보를 합치는 후보 비교 알고리즘을 제공한다.
class Retrieval:
    # 분류표 행·깊이·분류코드를 받아 검색 특징과 IDF를 준비한다.
    def __init__(self, rows, depth, codes, *, mall="", digest="", reviewed=None):
        # 1. 유효 경로마다 분류명 특징과 원본 행번호를 묶는다.
        labels = {}
        self.entries = []
        for row, path in catalog_paths(rows, depth):
            for label in path:
                if label not in labels:
                    labels[label] = _features(label)
            self.entries.append(Candidate(row, path, codes[row], tuple(labels[label] for label in path)))
        # 2. 각 분류표 경로를 문서로 보고 낱말·글자 조각의 IDF를 계산한다.
        self.word_idf = _idf(self.entries, lambda entry: set().union(*(label.words for label in entry.labels)))
        self.pair_idf = _idf(self.entries, lambda entry: set().union(*(label.pairs for label in entry.labels)))
        # 3. 작은 분류표는 모든 항목을 최종 비교 후보로 미리 준비한다.
        self.whole_catalog = (
            [self._option(entry) for entry in self.entries]
            if len(self.entries) <= FULL_CATALOG_LIMIT else None
        )
        self.mall = mall
        self.digest = digest
        self.reviewed = reviewed

    # 상품 입력을 받아 분류표 전체에서 점수가 양수인 상위 후보를 반환한다.
    def _rank(self, product):
        # 1. 입력의 각 줄을 별도 특징으로 변환한다.
        fields = [_features(text) for text in product.split("\n")]
        ranked = []
        scores = {}

        # 분류명 특징을 받아 현재 상품 입력의 최대 유사도 점수를 반환한다.
        def score(label):
            # 1. 이미 계산한 분류명 점수를 재사용한다.
            if label not in scores:
                scores[label] = max(_score(query, label, self.word_idf, self.pair_idf) for query in fields)
            return scores[label]

        # 2. 끝 분류명과 상위 분류명의 일치 정도를 각각 계산한다.
        for entry in self.entries:
            leaf = score(entry.labels[-1])
            parents = max((score(label) for label in entry.labels[:-1]), default=0)
            # 끝 분류명 점수는 2배, 상위 분류명 중 최대 점수는 0.55배로 반영한다.
            ranked.append((round(2 * leaf + 0.55 * parents, 6), entry))
        # 3. 점수 내림차순으로 정렬하고 동점이면 원본 분류표 행 순서를 유지한다.
        ranked.sort(key=lambda item: (-item[0], item[1].row))
        return [(score, entry) for score, entry in ranked if score > 0][:GLOBAL_CANDIDATE_LIMIT]

    # 분류표 후보와 선택적 점수를 받아 AI에 제시할 후보 사전을 반환한다.
    @staticmethod
    def _option(entry, score=None):
        # 1. 행번호를 후보 ID로 쓰고 경로와 분류코드를 함께 담는다.
        return {"id": entry.row, "path": list(entry.path), "code": entry.code, "score": score}

    # 상품 작업을 받아 가지 선택 요청을 내보내고 좁힌 경로·후보·사유를 반환한다.
    def _route(self, task):
        # 1. 전체 분류표에서 시작할 경로와 후보 묶음을 준비한다.
        context = ()
        branch = self.entries
        ancestor_terminals = []
        # 2. 후보 가지가 기준보다 크면 다음 단계의 분류명으로 묶는다.
        while len(branch) > BRANCH_LIMIT:
            groups = defaultdict(list)
            level = len(context)
            for entry in branch:
                # 현재 경로 자체가 등록된 끝 항목이면 별도 보관해 탐색 중 잃지 않는다.
                if len(entry.path) == level:
                    ancestor_terminals.append(entry)
                else:
                    groups[entry.path[level]].append(entry)
            if not groups:
                return context, ancestor_terminals, "registered_terminal_paths"
            options = []
            # 3. 각 가지의 하위 이름과 항목 수를 AI의 판단 자료로 제공한다.
            for index, (label, entries) in enumerate(groups.items()):
                children = list(dict.fromkeys(entry.path[level + 1] for entry in entries
                                              if len(entry.path) > level + 1))
                options.append({"id": index, "path": [*context, label],
                                "child_labels": children, "descendant_count": len(entries)})
            receipt = {"phase": "retrieval_route", "candidates": options, "reason": "semantic_branch_search"}
            task.trace["retrieval_passes"].append(receipt)
            # 4. AI가 고른 가지로 좁히며 선택을 보류하면 보관된 상위 끝 항목만 돌려준다.
            selected = yield Decision("retrieval_route", context, options, 1, allow_none=True)
            receipt["selected_route_id"] = selected[0]["id"] if selected else None
            if not selected:
                return context, ancestor_terminals, "route_abstained"
            context = tuple(selected[0]["path"])
            branch = groups[context[-1]]
        return context, ancestor_terminals + branch, "semantic_branch_reached"

    # 상품 작업을 받아 후보 선택 요청을 내보내고 최종 경로와 분류표 행번호를 반환한다.
    def walk(self, task):
        # 1. 분류표 해시와 탐색 기록을 초기화한다.
        task.trace.update(catalog_sha256=self.digest, retrieval_algorithm="semantic_catalog_v1",
                          retrieval_passes=[], review_reason=None)
        # 2. 검토 완료 결과는 판매처·분류표 해시·상품 입력이 모두 같을 때만 재사용한다.
        code = self.reviewed.lookup(self.mall, self.digest, task.product) if self.reviewed is not None else None
        if code is not None:
            # 검토된 분류코드도 현재 분류표에 정확히 하나 있어야 한다.
            matches = [entry for entry in self.entries if entry.code == code]
            if len(matches) != 1:
                raise SelectionError("reviewed code is missing or ambiguous in the catalog")
            entry, = matches
            task.trace.update(reviewed_reuse=True, selected_candidate_id=entry.row, selected_code=entry.code)
            return list(entry.path), entry.row

        # 3. 작은 분류표는 전체를 제시하고 큰 분류표는 가지 탐색과 전체 검색을 함께 쓴다.
        context = ()
        if self.whole_catalog is not None:
            options, reason = self.whole_catalog, "whole_catalog"
        else:
            context, branch, reason = yield from self._route(task)
            global_candidates = self._rank(task.product)
            # 4. 분류표 행번호를 기준으로 두 후보 목록의 중복을 제거한다.
            branch_ids = {entry.row for entry in branch}
            global_scores = {entry.row: score for score, entry in global_candidates}
            options = [self._option(entry, global_scores.get(entry.row)) for entry in branch]
            # 가지 탐색에 없던 전체 검색 후보를 보충해 다른 상위 분류의 후보도 비교한다.
            options.extend(self._option(entry, score) for score, entry in global_candidates
                           if entry.row not in branch_ids)
        # 5. 제시할 후보가 없으면 임의 분류 대신 검토 사유를 남긴다.
        if not options:
            task.trace["review_reason"] = "no_registered_candidates"
            return None, None

        # 6. 합친 후보를 기록하고 AI에 최종 항목 선택을 요청한다.
        receipt = {"phase": "retrieval_final", "candidates": options, "reason": reason}
        if self.whole_catalog is None:
            receipt.update(branch_candidate_count=len(branch), global_candidate_count=len(global_candidates))
        task.trace["retrieval_passes"].append(receipt)
        # 선택 응답의 후보 포함 여부는 category_tree._advance에서 검사한 뒤 이곳으로 돌아온다.
        selected = yield Decision("retrieval_final", context, options, 1, allow_none=True)
        receipt["selected_candidate_id"] = selected[0]["id"] if selected else None
        # 7. 선택된 경로·분류코드를 기록하거나 선택 보류 사유를 남긴다.
        if selected:
            choice, = selected
            task.trace.update(selected_candidate_id=choice["id"], selected_code=choice["code"])
            return choice["path"], choice["id"]
        task.trace["review_reason"] = "model_abstained_on_final_candidates"
        return None, None
