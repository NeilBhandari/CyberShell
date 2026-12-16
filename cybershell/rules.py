"""Source-free descriptions for local checks, the UI, and exported reports."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Rule:
    title: str
    evidence: str
    impact: str
    fix: str
    explanation: str
    severity: str = "Medium"
    status: str = "Needs review"

    def report(self, add, line, context):
        add(
            line,
            self.title,
            "QA",
            self.severity,
            self.evidence,
            self.impact,
            self.fix,
            self.status,
            context,
        )


EMPTY_IF = Rule(
    "Empty if statement",
    "A semicolon ends the conditional before any code runs.",
    "The next statement can run even when the condition is false.",
    "Put the intended conditional code inside braces. Document an intentional no-op.",
    "The condition controls an empty statement.",
)
INTEGER_ZERO = Rule(
    "Integer division by zero",
    "An integer literal is divided by zero or used with a zero remainder divisor.",
    "This operation can fail during compilation or at runtime.",
    "Use a nonzero divisor or handle the zero case before the operation.",
    "Integer division and remainder need a nonzero divisor.",
    "High",
    "Verified",
)
IDENTITY = Rule(
    "Java string compared by reference",
    "A string literal is compared using == or !=.",
    "Strings with the same text can be separate objects and compare unequal.",
    "Use the literal’s equals method for a null-safe comparison. Negate it for inequality.",
    "Java compares object identity here. Equal text can still fail the check.",
)
EQUALS_NULL = Rule(
    "Java equals called with null",
    "An instance call to equals passes a literal null.",
    "A null receiver throws. A non-null object following the equals contract returns false.",
    "Use == null or != null to check whether the reference is set.",
    "Calling a method on a missing object fails before equals can run.",
)
DECIMAL = Rule(
    "BigDecimal built from a floating-point literal",
    "The constructor takes a decimal floating-point literal.",
    "Rounding the input to binary first can leave unexpected digits in amounts or comparisons.",
    "Pass the original decimal text as a string when the exact digits matter.",
    "A floating-point number can lose precision before BigDecimal sees it.",
)
TRUNCATION = Rule(
    "Integer division before floating-point conversion",
    "Two integers are divided before the result is converted to a floating-point value.",
    "Any fractional part is lost before the value is stored or returned.",
    "Make one operand floating-point before dividing if a fraction is intended.",
    "Storing the answer as a decimal cannot restore the lost fraction.",
)
NAN = Rule(
    "Equality comparison with NaN",
    "An equality or inequality test uses NaN or Number.NaN.",
    "Under the standard bindings, equality always fails and inequality always succeeds.",
    "Use Number.isNaN(value) and negate it for inequality.",
    "NaN compares unequal even to itself.",
)
TYPEOF = Rule(
    "Invalid typeof comparison",
    "A typeof result is compared with a value it cannot return.",
    "The comparison can take the same branch for every input.",
    "Use a valid lowercase type name. Check null directly and use Array.isArray for arrays.",
    "typeof returns a string such as 'number', 'object' or 'undefined'.",
)
OBJECT = Rule(
    "Strict comparison with a new object",
    "Strict equality or inequality compares a value with a fresh object or array literal.",
    "The new reference always differs, even for equal contents.",
    "Check the relevant properties, array length or contents explicitly.",
    "A new array or object has its own identity.",
    "Medium",
    "Verified",
)
FOREACH = Rule(
    "Async callback in forEach",
    "An async function is passed directly to forEach.",
    "Array.forEach ignores returned promises. The caller may finish early or lose errors.",
    "Use for…of with await for sequential work or await Promise.all over map for parallel work.",
    "Array.forEach does not wait for async callbacks to finish.",
)
EXECUTOR = Rule(
    "Async Promise executor",
    "A new Promise receives an async function as its executor.",
    "A thrown error can reject the ignored inner promise and leave the outer promise pending.",
    "Return the async operation directly or use a synchronous executor with explicit rejection.",
    "The Promise constructor ignores the promise returned by its executor.",
)
RADIX = Rule(
    "parseInt passed directly to map",
    "A map call receives parseInt or Number.parseInt as its callback.",
    "Array.map passes the index as the second argument, changing the numeric base per element.",
    "Use an explicit callback such as value => Number.parseInt(value, 10) for decimal input.",
    "The array index becomes the base used to parse each number.",
)
SORT = Rule(
    "Numeric array sorted as text",
    "A numeric array literal calls sort without a comparator and text order differs from numeric order.",
    "Values such as 10 can appear before 2.",
    "Pass (a, b) => a - b for ascending numeric order.",
    "The default sort compares the digits as text.",
)
NULL_COMPARISON = Rule(
    "SQL equality comparison with NULL",
    "An equality or inequality predicate compares directly with NULL.",
    "Under standard SQL semantics the predicate is unknown, so matching rows can disappear.",
    "Use IS NULL or IS NOT NULL according to the intended condition.",
    "SQL needs a dedicated test for a missing value.",
)
NULL_LIST = Rule(
    "NULL in a NOT IN list",
    "The exclusion list contains a literal NULL.",
    "A value outside the list can produce an unknown result and fail the filter.",
    "Remove NULL from the list and decide explicitly how to handle missing values.",
    "A missing value in this list can prevent every row from matching.",
)
NULL_COUNT = Rule(
    "COUNT of literal NULL",
    "COUNT receives only a literal NULL.",
    "The count stays zero even when the query returns rows.",
    "Use COUNT(*) for all rows or COUNT(column) for non-null values.",
    "COUNT skips missing values, and this input is always missing.",
    "Medium",
    "Verified",
)
UPDATE = Rule(
    "UPDATE without a row filter",
    "The UPDATE has no outer WHERE clause or row limit.",
    "The statement may change every row in the target table.",
    "Confirm the intended rows with a read-only query. Add a precise filter if the update should be narrower.",
    "A condition inside a subquery alone cannot limit which rows get updated.",
    "High",
)
DELETE = Rule(
    "DELETE without a row filter",
    "The DELETE has no outer WHERE clause or row limit.",
    "The statement may remove every row in the target table.",
    "Check the intended rows with a read-only query. Add a precise filter if the deletion should be narrower.",
    "Without a filter the deletion may cover the whole table.",
    "High",
)

NONE_USE = Rule(
    "Operation on a known None value",
    "This path reaches an attribute, index or call with a None value.",
    "Python raises an exception if this path runs.",
    "Handle the absent value before using it or return early.",
    "This value is None on the path that uses it.",
    "High",
)
MIXED_ADD = Rule(
    "Incompatible types in addition",
    "This addition combines a known string with a number.",
    "The expression raises TypeError instead of producing a result.",
    "Parse the number or format it as text according to the intended output.",
    "Python does not implicitly convert between numbers and strings for addition.",
)
BAD_INDEX = Rule(
    "Index outside a known sequence",
    "The literal index is outside the known string or tuple length.",
    "This access raises IndexError.",
    "Check the length or adjust the index before reading.",
    "The requested position does not exist in this sequence.",
)
ZERO_OPERAND = Rule(
    "Python division by zero",
    "The numeric divisor on this path has a known zero value.",
    "Division or remainder by zero raises ZeroDivisionError.",
    "Handle zero before dividing and decide how empty inputs should behave.",
    "The divisor reaches this operation with a value of zero.",
    "High",
)
BAD_CALL = Rule(
    "Arguments do not match the imported function",
    "The supplied arguments cannot bind to the imported function signature.",
    "The call raises TypeError before the function runs.",
    "Compare the call with the definition and supply the required parameters.",
    "The caller and the function in another file disagree about the arguments.",
    "High",
)

C_FAMILY = (EMPTY_IF, INTEGER_ZERO, TRUNCATION)
SCRIPT = (EMPTY_IF, NAN, TYPEOF, OBJECT, FOREACH, EXECUTOR, RADIX, SORT)
CHECKS = {
    "Python": (NONE_USE, MIXED_ADD, BAD_INDEX, BAD_CALL, ZERO_OPERAND),
    "Java": (*C_FAMILY, IDENTITY, EQUALS_NULL, DECIMAL),
    "JavaScript": SCRIPT,
    "TypeScript": SCRIPT,
    "SQL": (NULL_COMPARISON, NULL_LIST, NULL_COUNT, UPDATE, DELETE),
    "C": C_FAMILY,
    "C++": C_FAMILY,
    "C#": C_FAMILY,
}
EXPLANATIONS = {r.title: r.explanation for group in CHECKS.values() for r in group}
