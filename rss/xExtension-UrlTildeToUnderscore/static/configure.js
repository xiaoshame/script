(function () {
	'use strict';

	if (window.__uttuInitialized) {
		return;
	}
	window.__uttuInitialized = true;

	function updateCategoryState(categoryEl) {
		const checkboxes = Array.from(categoryEl.querySelectorAll('.uttu-feed-checkbox'));
		const checkedCount = checkboxes.filter(function (cb) {
			return cb.checked;
		}).length;

		const toggle = categoryEl.querySelector('.uttu-category-toggle');
		if (toggle) {
			toggle.checked = checkboxes.length > 0 && checkedCount === checkboxes.length;
			toggle.indeterminate = checkedCount > 0 && checkedCount < checkboxes.length;
		}

		const countEl = categoryEl.querySelector('.uttu-category-count');
		if (countEl) {
			countEl.textContent = '(' + checkedCount + '/' + checkboxes.length + ')';
		}
	}

	function updateFormState(form) {
		if (!form) {
			return;
		}

		const categories = form.querySelectorAll('.uttu-category');
		categories.forEach(updateCategoryState);

		const totalChecked = form.querySelectorAll('.uttu-feed-checkbox:checked').length;
		const countEl = form.querySelector('.uttu-selected-count');
		if (countEl) {
			countEl.textContent = String(totalChecked);
		}
	}

	function applySearchFilter(input) {
		const form = input.closest('.uttu-form');
		if (!form) {
			return;
		}

		const keyword = input.value.trim().toLowerCase();
		const categories = form.querySelectorAll('.uttu-category');

		categories.forEach(function (categoryEl) {
			let visibleInCategory = 0;
			const items = categoryEl.querySelectorAll('.uttu-feed-item');

			items.forEach(function (item) {
				const haystack = item.getAttribute('data-search') || '';
				const matched = keyword === '' || haystack.indexOf(keyword) !== -1;
				item.classList.toggle('uttu-hidden', !matched);
				if (matched) {
					visibleInCategory++;
				}
			});

			categoryEl.classList.toggle('uttu-hidden', visibleInCategory === 0);
		});
	}

	function setVisibleCheckboxes(form, checked) {
		const items = form.querySelectorAll('.uttu-feed-item:not(.uttu-hidden)');
		items.forEach(function (item) {
			const cb = item.querySelector('.uttu-feed-checkbox');
			if (cb) {
				cb.checked = checked;
			}
		});
		updateFormState(form);
	}

	document.addEventListener('click', function (event) {
		const target = event.target;
		if (!(target instanceof Element)) {
			return;
		}

		if (target.classList.contains('uttu-select-all')) {
			const form = target.closest('.uttu-form');
			if (form) {
				setVisibleCheckboxes(form, true);
			}
		} else if (target.classList.contains('uttu-deselect-all')) {
			const form = target.closest('.uttu-form');
			if (form) {
				setVisibleCheckboxes(form, false);
			}
		}
	});

	document.addEventListener('change', function (event) {
		const target = event.target;
		if (!(target instanceof HTMLInputElement)) {
			return;
		}

		const form = target.closest('.uttu-form');
		if (!form) {
			return;
		}

		if (target.classList.contains('uttu-category-toggle')) {
			const categoryEl = target.closest('.uttu-category');
			if (!categoryEl) {
				return;
			}
			const visibleItems = categoryEl.querySelectorAll('.uttu-feed-item:not(.uttu-hidden)');
			visibleItems.forEach(function (item) {
				const cb = item.querySelector('.uttu-feed-checkbox');
				if (cb) {
					cb.checked = target.checked;
				}
			});
			updateFormState(form);
		} else if (target.classList.contains('uttu-feed-checkbox')) {
			updateFormState(form);
		}
	});

	document.addEventListener('input', function (event) {
		const target = event.target;
		if (target instanceof HTMLInputElement && target.classList.contains('uttu-search')) {
			applySearchFilter(target);
		}
	});

	document.addEventListener('reset', function (event) {
		const target = event.target;
		if (target instanceof HTMLFormElement && target.classList.contains('uttu-form')) {
			window.setTimeout(function () {
				const searchInput = target.querySelector('.uttu-search');
				if (searchInput instanceof HTMLInputElement) {
					applySearchFilter(searchInput);
				}
				updateFormState(target);
			}, 0);
		}
	});

	function initExistingForms() {
		document.querySelectorAll('.uttu-form').forEach(updateFormState);
	}

	if (document.readyState === 'loading') {
		document.addEventListener('DOMContentLoaded', initExistingForms);
	} else {
		initExistingForms();
	}

	// Re-sync indeterminate states when FreshRSS loads the configure panel dynamically
	const observer = new MutationObserver(function (mutations) {
		for (let i = 0; i < mutations.length; i++) {
			const addedNodes = mutations[i].addedNodes;
			for (let j = 0; j < addedNodes.length; j++) {
				const node = addedNodes[j];
				if (node instanceof Element) {
					if (node.classList.contains('uttu-form')) {
						updateFormState(node);
					} else {
						const nestedForm = node.querySelector('.uttu-form');
						if (nestedForm) {
							updateFormState(nestedForm);
						}
					}
				}
			}
		}
	});

	if (document.body) {
		observer.observe(document.body, { childList: true, subtree: true });
	}
})();
